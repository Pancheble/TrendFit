"""전성분을 저장한다. 원문을 그대로 두고, 나눠서 이름을 묶은 결과를 함께 둔다."""

from collections.abc import Iterable, Mapping
from datetime import date
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.cosmetics.models import IngredientList, ProductIngredient
from app.cosmetics.names import Read, read
from app.cosmetics.parse import key, split
from app.cosmetics.sources import SOURCES
from app.db import get_engine


class Label(NamedTuple):
    """공급처에서 가져온 상품 하나의 전성분."""

    raw: str
    complete: bool
    source_url: str | None
    fetched_on: date | None


def put(
    session: Session,
    product_id: UUID,
    raw: str,
    *,
    complete: bool,
    source: str,
    source_url: str | None = None,
    fetched_on: date | None = None,
) -> None:
    """상품의 전성분을 바꿔 넣는다. commit은 부르는 쪽이 한다."""
    if source not in SOURCES:
        raise ValueError(f"모르는 출처: {source}")
    found = read(raw)
    session.merge(
        IngredientList(
            product_id=product_id,
            raw=raw,
            # 읽을 이름이 하나도 없으면 확인한 것이 아니다
            complete=complete and bool(found),
            source=source,
            source_url=source_url,
            fetched_on=fetched_on,
        )
    )
    session.flush()
    _replace(session, product_id, found)


def _replace(session: Session, product_id: UUID, found: list[Read]) -> None:
    session.execute(
        delete(ProductIngredient).where(ProductIngredient.product_id == product_id)
    )
    session.add_all(
        ProductIngredient(product_id=product_id, position=i, **row._asdict())
        for i, row in enumerate(found)
    )
    session.flush()


def sync(session: Session, source: str, labels: Mapping[UUID, Label]) -> int:
    """공급처 하나의 전성분을 labels와 같게 맞춘다. 바뀐 상품 수를 돌려준다.

    labels에 없는 상품은 원문이 사라진 것이라 전성분도 지운다. 바뀌지 않은 상품은 건드리지
    않는다. 상품을 먼저 저장하고 부르고, commit은 부르는 쪽이 한다.
    """
    before = {
        product_id: Label(raw, complete, source_url, fetched_on)
        for product_id, raw, complete, source_url, fetched_on in session.execute(
            select(
                IngredientList.product_id,
                IngredientList.raw,
                IngredientList.complete,
                IngredientList.source_url,
                IngredientList.fetched_on,
            )
            .join(Product, Product.id == IngredientList.product_id)
            .where(Product.source == source)
        )
    }
    gone = before.keys() - labels.keys()
    session.execute(delete(IngredientList).where(IngredientList.product_id.in_(gone)))
    changed = len(gone)
    for product_id, label in labels.items():
        # 읽을 이름이 없는 글은 put이 확인하지 못한 것으로 저장한다
        saved = label._replace(complete=label.complete and bool(split(label.raw)))
        if before.get(product_id) != saved:
            put(session, product_id, source=source, **label._asdict())
            changed += 1
    return changed


def agree(raws: Iterable[str]) -> bool:
    """같은 상품이라고 묶인 글들의 성분이 같다. 적는 순서와 표기만 다른 것은 같게 본다."""
    different = set(raws)
    return len(different) < 2 or 1 == len(
        {
            frozenset(
                (r.ingredient or key(r.raw_name), r.may_contain) for r in read(raw)
            )
            for raw in different
        }
    )


def rematch(session: Session) -> int:
    """성분 이름 사전을 고친 뒤 원문을 다시 읽는다. 바뀐 상품 수를 돌려준다."""
    changed = 0
    for kept in session.scalars(select(IngredientList)).all():
        before = session.execute(
            select(
                ProductIngredient.raw_name,
                ProductIngredient.ingredient,
                ProductIngredient.may_contain,
            )
            .where(ProductIngredient.product_id == kept.product_id)
            .order_by(ProductIngredient.position)
        ).all()
        if [tuple(row) for row in before] != [tuple(row) for row in read(kept.raw)]:
            _replace(session, kept.product_id, read(kept.raw))
            changed += 1
    session.commit()
    return changed


if __name__ == "__main__":
    with Session(get_engine()) as session:
        print(f"다시 묶은 상품: {rematch(session)}개")
