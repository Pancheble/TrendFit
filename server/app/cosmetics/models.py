from datetime import date
from uuid import UUID

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class IngredientList(Base):
    """상품 하나의 전성분. 원문과 출처를 그대로 남긴다.

    줄이 없으면 전성분을 확인하지 못한 상품이다. Open Beauty Facts에서 온 것은 ODbL이라
    상품 표와 섞지 않고 여기에만 둔다(docs/architecture/reference/DATA_SOURCES.md).
    """

    __tablename__ = "ingredient_lists"

    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    raw: Mapped[str]  # 포장이나 공급처에 적힌 그대로
    # 일부만 적혔거나, 같은 상품으로 묶인 줄끼리 성분이 다르면 False다. 어느 성분이 든
    # 것인지 알 수 없어 조건을 확인하지 못한다
    complete: Mapped[bool]
    source: Mapped[str]  # sources.py의 이름
    source_url: Mapped[str | None]
    fetched_on: Mapped[date | None]


class ProductIngredient(Base):
    """전성분의 성분 하나. 적힌 순서대로 둔다."""

    __tablename__ = "product_ingredients"

    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("ingredient_lists.product_id", ondelete="CASCADE"),
        primary_key=True,
    )
    position: Mapped[int] = mapped_column(primary_key=True)
    raw_name: Mapped[str]
    # 같은 성분이면 이름이 달라도 같은 값이다(names.py의 INCI). 모르는 이름이면 null
    ingredient: Mapped[str | None] = mapped_column(index=True)
    # "들어 있을 수 있음"으로 적힌 것. 넣을 성분으로는 세지 않고 뺄 성분으로는 센다
    may_contain: Mapped[bool] = mapped_column(server_default="false")
