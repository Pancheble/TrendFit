"""상품을 검색 엔진에 넣는다. 바뀐 것이 있을 때만 새 색인을 만들어 한 번에 갈아 끼운다.

    python -m app.search.index

1분마다 돌린다. 상품이 바뀌는 곳마다 색인을 고치는 코드를 두지 않아서 빠뜨릴 일이 없다.
만드는 동안에는 전 색인으로 찾는다.
"""

import hashlib
import json
import logging
import re
import sys
from datetime import UTC, datetime
from itertools import batched
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.catalog.models import Product, ProductEmbedding
from app.contract import ProductKind
from app.db import get_engine
from app.outfit.listen import KINDS
from app.search import reader
from app.search.engine import ALIAS, Down, send

logger = logging.getLogger(__name__)

LOCK = 47  # 색인 만들기끼리만 쓰는 잠금 번호
TIMEOUT = 60.0  # 초
CHUNK = 1_000

TEXT = {"type": "text", "analyzer": "korean"}
WORD = {"type": "keyword"}
SETTINGS = {
    "number_of_shards": 1,
    "number_of_replicas": 0,
    "analysis": {
        "tokenizer": {
            # '청바지'를 '바지'로도 찾게 합친 말과 나눈 말을 함께 둔다
            "nori": {"type": "nori_tokenizer", "decompound_mode": "mixed"}
        },
        "analyzer": {
            "korean": {
                "type": "custom",
                "tokenizer": "nori",
                # 조사와 어미를 뺀다
                "filter": ["nori_part_of_speech", "lowercase"],
            }
        },
    },
}
PROPERTIES: dict[str, Any] = {
    "name": TEXT,
    "brand": TEXT,
    "description": TEXT,
    "price": {"type": "integer"},
    **{
        field: WORD
        for field in (
            "category",
            "kinds",
            "color",
            "fit",
            "pattern",
            "length",
            "materials",
            "moods",
        )
    },
}


def run() -> int | None:
    """넣은 상품 수. 바뀐 것이 없으면 null이다."""
    with get_engine().begin() as lock:
        lock.execute(select(func.pg_advisory_xact_lock(LOCK)))
        with Session(get_engine()) as session:
            found = documents(session)
        mappings: dict[str, Any] = {"dynamic": "strict", "properties": {**PROPERTIES}}
        settings = SETTINGS
        size = next((len(d["vector"]) for d in found.values() if "vector" in d), None)
        if size:
            mappings["properties"]["vector"] = {
                "type": "knn_vector",
                "dimension": size,
                "method": {
                    "name": "hnsw",
                    "engine": "faiss",
                    "space_type": "cosinesimil",
                },
            }
            settings = {**SETTINGS, "knn": True}
        content = json.dumps([settings, mappings, found], sort_keys=True)
        fingerprint = hashlib.sha256(content.encode()).hexdigest()
        mappings["_meta"] = {"fingerprint": fingerprint}

        old = send("GET", f"{ALIAS}-*")
        for index in old.values():
            meta = index["mappings"].get("_meta", {})
            if ALIAS in index["aliases"] and meta.get("fingerprint") == fingerprint:
                return None

        new = f"{ALIAS}-{datetime.now(UTC):%Y%m%d%H%M%S%f}"
        send("PUT", new, {"settings": settings, "mappings": mappings}, TIMEOUT)
        for chunk in batched(found.items(), CHUNK, strict=False):
            lines = [
                json.dumps(line)
                for product_id, document in chunk
                for line in ({"index": {"_id": product_id}}, document)
            ]
            body = ("\n".join(lines) + "\n").encode()
            if send("POST", f"{new}/_bulk", body, TIMEOUT)["errors"]:
                raise RuntimeError("넣지 못한 상품이 있음")
        send("POST", f"{new}/_refresh", timeout=TIMEOUT)
        # 한 요청이라 색인이 없는 틈이 없다. 만들다 만 것도 함께 지운다
        actions = [{"remove_index": {"index": name}} for name in old]
        add = {"add": {"index": new, "alias": ALIAS}}
        send("POST", "_aliases", {"actions": [*actions, add]}, TIMEOUT)
        return len(found)


def documents(session: Session) -> dict[str, dict[str, Any]]:
    """상품 ID → 색인에 넣을 내용. 합성 상품은 넣지 않는다."""
    vectors = {
        product_id: vector
        for product_id, vector in session.execute(
            select(ProductEmbedding.product_id, ProductEmbedding.vector).where(
                ProductEmbedding.model == reader.EMBEDDING
            )
        )
    }
    found = {}
    rows = session.execute(
        select(
            Product.id,
            Product.name,
            Product.brand,
            Product.description,
            Product.price,
            Product.attributes,
        )
        .where(Product.kind != ProductKind.SYNTHETIC)
        .order_by(Product.id)
    )
    for product_id, name, brand, description, price, attributes in rows:
        values = attributes.model_dump(mode="json")
        color = values.pop("color")
        document = {
            "name": name,
            "brand": brand,
            "description": description,
            "price": price,
            "color": color and color["name"],
            "kinds": [
                kind
                for kind, sort in KINDS.items()
                if sort.part is attributes.category and re.search(sort.named, name)
            ],
            **values,
        }
        if product_id in vectors:
            document["vector"] = vectors[product_id]
        found[str(product_id)] = document
    return found


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        count = run()
    except Down as down:  # 아직 뜨는 중이거나 꺼져 있다. 다음에 다시 한다
        sys.exit(f"검색 색인: 검색 엔진에 닿지 못함 ({down})")
    if count is not None:
        print(f"검색 색인: 상품 {count}개", flush=True)
