"""상품 태깅 배치. 새 상품과 내용이 바뀐 상품만 태깅한다.

    python -m app.catalog.tagging           새 상품과 바뀐 상품
    python -m app.catalog.tagging --failed  마지막 태깅이 실패한 상품만

상품 속성은 고친 값 > 등록된 값 > 자동 태깅 순서로 정한다. 자동 태깅은 비어 있는 속성만
채운다.

- 보이는 속성은 사진을, 소재는 설명을 먼저 쓴다. 둘이 다르면 검토 목록에도 넣는다.
- 확신도가 낮은 값은 상품에 넣지 않고 검토 목록에만 넣는다.
- 실패한 상품은 저절로 다시 하지 않는다. 같은 이유로 계속 실패하며 돈을 쓰지 않게 한다.
"""

import hashlib
import json
import logging
import sys
import time
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from typing import Any, NamedTuple
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.catalog import tagger
from app.catalog.models import (
    Product,
    ProductEmbedding,
    ProductTag,
    ReviewReason,
    TagReview,
    TagRun,
    TagSource,
)
from app.catalog.photos import file_of
from app.catalog.tagger import Guess, Meter, Reading, Source
from app.catalog.virtual import lab
from app.contract import Attributes, Category, ColorName, Embedding, ProductKind
from app.db import get_engine

logger = logging.getLogger(__name__)

# 정한 시작값이다. 정답과 비교해(#59) 고친다
MIN_CONFIDENCE = 0.7
# 사진으로는 알기 어려워 설명을 먼저 쓰는 속성
TEXT_FIRST = {"materials"}
# 카테고리마다 뜻이 있는 속성. 나머지는 모델이 답해도 버린다.
# 기초·헤어 제품의 색은 용기 색이라 속성에 넣지 않는다
USED: dict[Category, set[str]] = {
    Category.SHOES: {"category", "color", "pattern", "materials", "moods"},
    Category.BAG: {"category", "color", "pattern", "materials", "moods"},
    Category.HAT: {"category", "color", "pattern", "materials", "moods"},
    Category.LIP: {"category", "color", "moods"},
    Category.SKINCARE: {"category"},
    Category.HAIRCARE: {"category"},
}
WORKERS = 8  # 함께 태깅할 상품 수. DB 연결 풀(15개)보다 적게 둔다
LOCK = 46  # 태깅 배치끼리만 쓰는 잠금 번호


class Target(NamedTuple):
    product_id: UUID
    text: str
    image_url: str | None

    @property
    def fingerprint(self) -> str:
        # ponytail: 사진은 주소로만 본다. 같은 주소의 사진을 갈아 끼우면 모른다
        content = json.dumps([tagger.NAME, self.text, self.image_url])
        return hashlib.sha256(content.encode()).hexdigest()


class Summary(NamedTuple):
    done: int
    failed: int
    cost_usd: Decimal


def run(only_failed: bool = False) -> Summary:
    # 손으로 돌린 것과 주기 실행이 겹치면 줄을 선다. 뒤에 선 쪽은 앞에서 끝낸 상품을
    # 다시 부르지 않는다. 연결을 닫으면 저절로 풀린다
    with get_engine().begin() as lock:
        lock.execute(select(func.pg_advisory_xact_lock(LOCK)))
        with Session(get_engine()) as session:
            waiting = targets(session, only_failed)
        with ThreadPoolExecutor(WORKERS) as pool:
            runs = list(pool.map(tag, waiting))
    failed = sum(run.error is not None for run in runs)
    return Summary(
        len(runs) - failed, failed, sum((run.cost_usd for run in runs), Decimal(0))
    )


def targets(session: Session, only_failed: bool) -> list[Target]:
    last = (
        select(TagRun.product_id, TagRun.fingerprint, TagRun.error)
        .ext(distinct_on(TagRun.product_id))
        .order_by(TagRun.product_id, TagRun.id.desc())
        .subquery()
    )
    rows = session.execute(
        select(
            Product.id,
            Product.name,
            Product.description,
            Product.image_url,
            last.c.fingerprint,
            last.c.error,
        )
        .outerjoin(last, last.c.product_id == Product.id)
        .where(Product.kind != ProductKind.SYNTHETIC)
        .order_by(Product.created_at, Product.id)
    )
    found = []
    for product_id, name, description, image_url, fingerprint, error in rows:
        target = Target(product_id, f"{name}\n{description}".strip(), image_url)
        wanted = error is not None if only_failed else fingerprint != target.fingerprint
        if wanted:
            found.append(target)
    return found


def tag(target: Target) -> TagRun:
    """상품 하나를 한 번 태깅한다. 실패해도 원인과 쓴 돈을 남기고 넘어간다."""
    meter = Meter()
    started = time.perf_counter()
    readings: dict[TagSource, Reading] = {}
    embeddings: list[Embedding] = []
    error = None
    # 모델을 부르는 동안에는 상품을 잠그지 않는다
    try:
        source = Source(target.text, load_image(target.image_url))
        # 싼 쪽을 먼저 한다. 여기서 실패하면 LLM은 부르지 않는다
        embeddings = tagger.embed(source, meter)
        readings = tagger.read(source, meter)
    except Exception as failure:
        logger.exception("태깅 실패: %s", target.product_id)
        error = f"{type(failure).__name__}: {failure}"[:1000]
    result = TagRun(
        product_id=target.product_id,
        tagger=tagger.NAME,
        fingerprint=target.fingerprint,
        error=error,
        cost_usd=meter.cost_usd,
        duration_ms=round((time.perf_counter() - started) * 1000),
    )
    with Session(get_engine(), expire_on_commit=False) as session:
        # 고치는 명령(review.py)과 겹치지 않게 상품을 잠근다
        product = session.get(Product, target.product_id, with_for_update=True)
        if product is None:  # 그 사이 지워졌다
            return result
        session.add(result)
        if error is None:
            save(session, product, readings, embeddings)
        session.commit()
    return result


def load_image(url: str | None) -> bytes | None:
    """주소가 있는데 못 읽으면 실패다."""
    if not url or url.startswith("https://"):
        return None
    return file_of(url).read_bytes()


def save(
    session: Session,
    product: Product,
    readings: Mapping[TagSource, Reading],
    embeddings: list[Embedding],
) -> None:
    mine = ProductTag.product_id == product.id
    filled = set(
        session.scalars(select(ProductTag.attribute).where(mine, ProductTag.applied))
    )
    fixed = set(
        session.scalars(
            select(TagReview.attribute).where(
                TagReview.product_id == product.id, TagReview.resolved_at.is_not(None)
            )
        )
    )
    session.execute(delete(ProductTag).where(mine))
    session.execute(
        delete(TagReview).where(
            TagReview.product_id == product.id, TagReview.resolved_at.is_(None)
        )
    )
    session.execute(
        delete(ProductEmbedding).where(ProductEmbedding.product_id == product.id)
    )

    category = product.attributes.category
    # 지난번에 자동으로 채운 값은 비우고 시작한다. 남는 것은 등록된 값과 고친 값이다
    values = product.attributes.model_dump(mode="json")
    blank = Attributes(category=category).model_dump(mode="json")
    values |= {name: blank[name] for name in filled - fixed}

    for attribute in USED.get(category, set(Reading.model_fields)):
        guesses: dict[TagSource, Guess[Any]] = {
            source: guess
            for source, reading in readings.items()
            if (guess := getattr(reading, attribute))
        }
        if not guesses:
            continue
        first = TagSource.TEXT if attribute in TEXT_FIRST else TagSource.IMAGE
        chosen = first if first in guesses else next(iter(guesses))
        conflict = differ([guess.value for guess in guesses.values()])
        # 둘이 같으면 더 확신하는 쪽을 믿는다
        confidence = (
            guesses[chosen].confidence
            if conflict
            else max(guess.confidence for guess in guesses.values())
        )
        known = attribute in fixed or bool(values[attribute])
        applied = not known and confidence >= MIN_CONFIDENCE
        if applied:
            values[attribute] = to_attribute(attribute, guesses[chosen].value)
        if attribute not in fixed:
            if conflict:
                reason = ReviewReason.CONFLICT
            elif not known and not applied:
                reason = ReviewReason.LOW_CONFIDENCE
            else:
                reason = None
            if reason:
                session.add(
                    TagReview(product_id=product.id, attribute=attribute, reason=reason)
                )
        session.add_all(
            ProductTag(
                product_id=product.id,
                attribute=attribute,
                source=source,
                value=guess.model_dump(mode="json")["value"],
                confidence=guess.confidence,
                applied=applied and source == chosen,
            )
            for source, guess in guesses.items()
        )
    product.attributes = Attributes.model_validate(values)
    session.add_all(
        ProductEmbedding(product_id=product.id, model=e.model, vector=list(e.vector))
        for e in embeddings
    )


def differ(values: list[Any]) -> bool:
    """소재나 분위기처럼 여럿인 속성은 겹치는 값이 하나도 없을 때만 다르다고 본다."""
    if len(values) < 2:
        return False
    one, other = values
    if isinstance(one, tuple):
        return set(one).isdisjoint(other)
    return bool(one != other)


def to_attribute(attribute: str, value: Any) -> Any:
    if attribute == "color" and value:
        return lab(ColorName(value)).model_dump(mode="json")
    return value


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    summary = run(only_failed="--failed" in sys.argv[1:])
    print(
        f"태깅: 성공 {summary.done}개, 실패 {summary.failed}개, "
        f"비용 {summary.cost_usd}달러"
    )
