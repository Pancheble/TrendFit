"""로컬 화면에 보일 첫 상품을 넣는다. 여러 번 돌려도 늘어나지 않는다."""

from uuid import UUID

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.contract import (
    Attributes,
    Category,
    Color,
    ColorName,
    Fit,
    Length,
    Material,
    Mood,
    Pattern,
    ProductKind,
)
from app.db import get_engine


def seed(session: Session) -> None:
    session.execute(
        insert(Product)
        .values(
            id=UUID("00000000-0000-4000-8000-000000000001"),
            kind=ProductKind.VIRTUAL_SELLER,
            name="울 블렌드 싱글 재킷",
            price=89_000,
            attributes=Attributes(
                category=Category.OUTER,
                color=Color(name=ColorName.NAVY, l=20, a=2, b=-18),
                fit=Fit.REGULAR,
                pattern=Pattern.SOLID,
                length=Length.REGULAR,
                materials=(Material.WOOL, Material.POLYESTER),
                moods=(Mood.FORMAL, Mood.MINIMAL),
            ),
        )
        .on_conflict_do_nothing()
    )
    session.commit()


if __name__ == "__main__":
    with Session(get_engine()) as session:
        seed(session)
