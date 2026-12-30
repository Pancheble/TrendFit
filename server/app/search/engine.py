"""OpenSearch에서 후보를 찾는다. 여기서 나온 가격은 믿지 않는다(router.py가 DB로 본다).

문서 하나는 상품의 이름, 설명, 속성, 가격이다. 재고는 주문마다 바뀌어서 넣지 않는다.
"""

import json
import os
from collections.abc import Sequence
from http.client import HTTPException
from typing import Any, NamedTuple
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID

from app.contract import Category, Embedding, categories_of
from app.outfit.listen import KINDS
from app.search.reader import SearchConditions, attributes_of

ALIAS = "products"
TIMEOUT = 3.0  # 초. 재지 않고 정한 시작값이다
# ponytail: 순위 앞쪽 이만큼만 DB로 확인하고 센다. 더 깊이 넘겨 보는 사람이 생기면
# search_after로 이어 받는다
LIMIT = 1_000
NEAREST = 100  # 뜻 검색으로 가져올 수
RRF = 60  # 순위를 합칠 때 앞순위에 너무 쏠리지 않게 더하는 수. 널리 쓰는 값이다
BOOST = 3.0  # 속성 하나가 맞을 때 더하는 점수. 재지 않고 정한 시작값이다(#60)
FIELDS = ["name^3", "brand^2", "description"]


class Down(Exception):
    """검색 엔진이 없거나, 꺼져 있거나, 아직 색인을 만들지 않았다."""


class Hits(NamedTuple):
    scores: dict[UUID, float]
    capped: bool  # 더 있지만 LIMIT까지만 가져왔다
    loose: bool  # 단어가 모두 든 상품이 없어서 단어를 순서에만 썼다


def send(
    method: str, path: str, body: Any = None, timeout: float = TIMEOUT
) -> dict[str, Any]:
    """body가 bytes면 그대로, 아니면 JSON으로 보낸다."""
    url = os.environ.get("SEARCH_URL")
    if not url:
        raise Down("SEARCH_URL이 없음")
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    request = Request(
        f"{url}/{path}",
        method=method,
        data=None if body is None else data,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            found: dict[str, Any] = json.load(response)
            return found
    except HTTPError as error:
        with error:
            if error.code == 400:  # 꺼진 것이 아니라 우리가 잘못 물었다
                raise RuntimeError(error.read().decode()[:1000]) from error
        raise Down(str(error)) from error
    except (OSError, ValueError, HTTPException) as error:
        raise Down(str(error)) from error


def fuse(rankings: Sequence[Sequence[UUID]]) -> dict[UUID, float]:
    """순위 여럿을 합친다(RRF). 점수의 단위가 달라도 순위만 보니 섞을 수 있다."""
    scores: dict[UUID, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, 1):
            scores[item] = scores.get(item, 0) + 1 / (RRF + rank)
    return scores


def find(conditions: SearchConditions, priced: bool, meaning: Embedding | None) -> Hits:
    """조건으로 거른 안에서 단어 검색을 하고, meaning이 있으면 뜻 검색과 합친다."""
    filters = _filters(conditions)
    # 가격만 있으면 되는 필터는 찾는 말이 아니다. 이것만으로 상품을 다 꺼내지 않는다
    known = bool(filters)
    if priced:
        filters.append({"exists": {"field": "price"}})
    scores, total = _words(conditions, filters, known, strict=True)
    loose = bool(conditions.text) and not scores
    if loose:
        scores, total = _words(conditions, filters, known, strict=False)
    if meaning:
        near = _near(meaning, filters)
        ranked = sorted(scores, key=lambda item: -scores[item])
        scores = fuse([ranked, near])
    return Hits(scores, total > LIMIT, loose)


def _filters(conditions: SearchConditions) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    kinds, categories = types(conditions)
    if kinds or categories:
        either = [{"terms": {"kinds": kinds}}, {"terms": {"category": categories}}]
        found.append({"bool": {"should": either, "minimum_should_match": 1}})
    if conditions.colors:
        found.append({"terms": {"color": conditions.colors}})
    price = {"gte": conditions.min_price, "lte": conditions.max_price}
    price = {name: value for name, value in price.items() if value is not None}
    if price:
        found.append({"range": {"price": price}})
    return found


def types(conditions: SearchConditions) -> tuple[list[str], list[Category]]:
    """ "아우터 재킷"은 재킷만, "뷰티 틴트"는 틴트만, "재킷이랑 가방"은 둘 중 하나다."""
    narrowed = {KINDS[kind].part for kind in conditions.kinds}
    wide = [categories_of(shelf) for shelf in conditions.categories]
    return list(conditions.kinds), [
        category for parts in wide if not narrowed & {*parts} for category in parts
    ]


def _words(
    conditions: SearchConditions,
    filters: list[dict[str, Any]],
    known: bool,
    strict: bool,
) -> tuple[dict[UUID, float], int]:
    should: list[dict[str, Any]] = [
        {"constant_score": {"filter": {"term": {field: value}}, "boost": BOOST}}
        for field, values in attributes_of(conditions).items()
        for value in values
    ]
    must: list[dict[str, Any]] = []
    if conditions.text:
        words = {
            "multi_match": {
                "query": conditions.text,
                "fields": FIELDS,
                "type": "cross_fields",  # 브랜드와 이름에 나뉘어 있어도 된다
                "operator": "and" if strict else "or",
            }
        }
        (must if strict else should).append(words)
    query = {
        "bool": {
            "filter": filters,
            "must": must,
            "should": should,
            # 아는 조건이 하나도 없으면 무엇이든 하나는 맞아야 한다
            "minimum_should_match": 0 if known or must else 1,
        }
    }
    if not (known or must or should):
        return {}, 0
    found = send(
        "POST",
        f"{ALIAS}/_search",
        {
            "query": query,
            "size": LIMIT,
            "_source": False,
            "track_total_hits": LIMIT + 1,
            "track_scores": True,
            # LIMIT에서 잘릴 때 살 수 있는 상품을 먼저 남긴다
            "sort": ["_score", {"price": {"order": "asc", "missing": "_last"}}],
        },
    )["hits"]
    scores = {UUID(hit["_id"]): float(hit["_score"]) for hit in found["hits"]}
    return scores, found["total"]["value"]


def _near(meaning: Embedding, filters: list[dict[str, Any]]) -> list[UUID]:
    knn = {
        "vector": meaning.vector,
        "k": NEAREST,
        "filter": {"bool": {"filter": filters}},
    }
    found = send(
        "POST",
        f"{ALIAS}/_search",
        {"query": {"knn": {"vector": knn}}, "size": NEAREST, "_source": False},
    )
    return [UUID(hit["_id"]) for hit in found["hits"]["hits"]]
