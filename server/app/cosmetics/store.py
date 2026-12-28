"""전성분을 저장한다. 원문을 그대로 두고, 나눠서 이름을 묶은 결과를 함께 둔다."""

from datetime import date
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.cosmetics.models import IngredientList, ProductIngredient
from app.cosmetics.names import Read, read
from app.cosmetics.sources import SOURCES
from app.db import get_engine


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
