"""추천에 넣을 상품을 고르는 규칙. 홈, 코디, 입어 보기의 후보가 함께 쓴다.

- 성별: 남성에게는 남성용과 공용, 여성에게는 여성용과 공용을 추천한다. 모르는 상품은
  공용으로 보지 않고, 맞는 상품이 하나도 없는 분류에서만 쓴다. 반대 성별은 쓰지 않는다.
  원피스는 남성용이 거의 없어, 모르는 것도 남성에게 추천하지 않는다.
- 출처: 가격이 있는 실제 상품이 있는 분류에서는 가상 입점사 상품을 추천하지 않는다.
  가상 상품은 우리 사이트에서 결제할 수 있어서, 가상 상품으로 시작한 코디는 가상
  상품으로 채운다.

목록, 검색, 직접 고르기에는 쓰지 않는다. 거기서는 사람이 고른 조건만 따른다.
"""

from collections.abc import Collection
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import ColumnElement, select, tuple_
from sqlalchemy.orm import Session

from app.catalog.models import Product, visible
from app.contract import Category, Gender, ProductKind
from app.shop.models import User

# 화장품은 성별을 나누지 않는다
GENDERED = frozenset(
    {
        Category.OUTER,
        Category.TOP,
        Category.BOTTOM,
        Category.DRESS,
        Category.SHOES,
        Category.BAG,
        Category.HAT,
    }
)
ONE_SIDE = frozenset({Gender.MALE, Gender.FEMALE})


class Cell(NamedTuple):
    """규칙이 보는 것만. 상품이 많아도 서로 다른 것은 몇십 개다."""

    category: Category
    gender: Gender
    kind: ProductKind
    priced: bool


def suits(gender: Gender, wanted: Gender) -> bool:
    return gender in (wanted, Gender.UNISEX)


def opposite(gender: Gender, wanted: Gender | None) -> bool:
    return wanted is not None and gender in ONE_SIDE and gender != wanted


def allowed(
    cells: Collection[Cell], wanted: Gender | None = None, samples: bool = False
) -> set[Cell]:
    """추천해도 되는 것. samples면 가상 상품으로 시작한 코디다."""
    found: set[Cell] = set()
    for category in {cell.category for cell in cells}:
        here = {cell for cell in cells if cell.category is category}
        virtual = {cell for cell in here if cell.kind is ProductKind.VIRTUAL_SELLER}
        if samples:
            here = virtual or here
        if wanted and category in GENDERED:
            unknown = {cell for cell in here if cell.gender is Gender.UNKNOWN}
            if category is Category.DRESS and wanted is Gender.MALE:
                unknown = set()
            here = {cell for cell in here if suits(cell.gender, wanted)} or unknown
        if any(cell.kind is ProductKind.REAL and cell.priced for cell in here):
            here -= virtual
        found |= here
    return found


def allowed_in(
    session: Session, wanted: Gender | None, *filters: ColumnElement[bool]
) -> ColumnElement[bool]:
    """같은 규칙을 SQL 조건으로 바꾼 것. filters에 맞는 상품 안에서 따진다."""
    columns = (
        Product.attributes["category"].astext,
        Product.gender,
        Product.kind,
        Product.price.is_not(None),
    )
    rows = session.execute(
        select(*columns)
        .where(visible(), *filters)
        # 상품이 많아도 몇십 줄만 받는다
        .distinct()
    )
    cells = {Cell(Category(row[0]), *row[1:]) for row in rows}
    return tuple_(*columns).in_([tuple(c) for c in allowed(cells, wanted)])


def clothes_for(session: Session, user_id: UUID | None) -> Gender | None:
    """추천받을 옷으로 고른 것. 고르지 않았으면 null이고 성별로 거르지 않는다."""
    if user_id is None:
        return None
    picked = session.scalar(select(User.clothes_for).where(User.id == user_id))
    return Gender(picked) if picked else None


def dressed_for(
    session: Session, user_id: UUID | None, worn: Collection[Gender]
) -> Gender | None:
    """함께 입을 옷을 누구 것에서 고를지. 이미 입은 옷이 프로필보다 먼저다.

    남성이 여성용 니트를 직접 골랐으면 그 니트에 맞춘다. 남성용과 여성용을 함께 입고
    있으면 어느 쪽인지 말할 수 없어 거르지 않는다.
    """
    sides = ONE_SIDE & set(worn)
    if sides:
        return next(iter(sides)) if len(sides) == 1 else None
    return clothes_for(session, user_id)
