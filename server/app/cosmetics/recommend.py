"""조건에 맞는 화장품을 고른다.

- 성분이 들었는지는 전성분 표로만 확인한다. 상품명, 설명, LLM의 말은 쓰지 않는다.
- 전성분을 끝까지 확인한 상품만 나온다.
- 뺄 성분이 있으면 모르는 이름이 하나라도 섞인 상품도 뺀다. 그 이름이 뺄 성분의 다른
  이름일 수 있어서다. 몇 개를 이렇게 뺐는지 함께 돌려준다.
- 피부 타입은 순서에만 쓴다. 어떤 피부 타입을 골라도 끝까지 보면 나오는 상품은 같다.
"""

from collections.abc import Sequence
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, select, type_coerce
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session, selectinload

from app.catalog.models import Product
from app.contract import Category, ProductKind
from app.cosmetics.conditions import COSMETICS, Conditions
from app.cosmetics.models import IngredientList, ProductIngredient
from app.cosmetics.names import TERMS
from app.cosmetics.skin import RULES, Rule
from app.reco.models import Ranking

PAGE_SIZE = 24


class Found(NamedTuple):
    product: Product
    list: IngredientList
    ingredients: Sequence[ProductIngredient]


class Result(NamedTuple):
    items: list[Found]
    total: int  # 조건에 맞는 상품 수
    unverified: int  # 전성분을 확인하지 못해 뺀 상품 수. 조건에 맞는지 알 수 없다


def members(keys: Sequence[str]) -> list[str]:
    return [name for key in keys for name in TERMS[key].ingredients]


def has(names: Sequence[str], *, surely: bool) -> ColumnElement[bool]:
    """이 성분 중 하나가 전성분에 있다. surely면 "들어 있을 수 있음"은 세지 않는다.

    상품마다 EXISTS로 물으면, PostgreSQL이 화장품 수를 적게 어림해 성분을 거듭 훑는 때가
    있다(흉내 낸 화장품 9,242개에서 2초 넘게). 맞는 상품을 한 번에 모아 견준다.
    """
    found = select(ProductIngredient.product_id).where(
        ProductIngredient.ingredient.in_(names)
    )
    if surely:
        found = found.where(ProductIngredient.may_contain.is_(False))
    return Product.id.in_(found)


def recommend(session: Session, conditions: Conditions, offset: int = 0) -> Result:
    category = type_coerce(Product.attributes, JSONB)["category"].astext
    scope = [
        Product.kind != ProductKind.SYNTHETIC,
        category.in_(COSMETICS)
        if conditions.category is None
        else category == conditions.category,
    ]
    listed = Product.id.in_(
        select(IngredientList.product_id).where(IngredientList.complete)
    )
    unread = Product.id.in_(
        select(ProductIngredient.product_id).where(
            ProductIngredient.ingredient.is_(None)
        )
    )
    verified = and_(listed, ~unread) if conditions.exclude else listed
    wanted = [has(TERMS[k].ingredients, surely=True) for k in conditions.include]
    unwanted = [has(TERMS[k].ingredients, surely=False) for k in conditions.exclude]
    fits = [*scope, verified, *wanted, *(~found for found in unwanted)]

    # 확인하지 못한 것 중에서도, 뺄 성분이 보이는 상품은 어차피 맞지 않으니 세지 않는다
    unverified = session.scalar(
        select(func.count())
        .select_from(Product)
        .where(*scope, ~verified, *(~found for found in unwanted))
    )
    total = session.scalar(select(func.count()).select_from(Product).where(*fits))
    rule = RULES[conditions.skin_type] if conditions.skin_type else Rule()
    order = [
        and_(
            category == Category.SKINCARE, has(members(rule.first), surely=True)
        ).desc(),
        has(members(rule.last), surely=False).asc(),
    ]
    products = session.scalars(
        select(Product)
        .outerjoin(Ranking, Ranking.product_id == Product.id)
        .where(*fits)
        .options(selectinload(Product.sizes))
        .order_by(
            *order,
            Ranking.score.desc().nulls_last(),
            Product.created_at.desc(),
            Product.id,
        )
        .offset(offset)
        .limit(PAGE_SIZE)
    ).all()
    ids = [product.id for product in products]
    lists = {
        row.product_id: row
        for row in session.scalars(
            select(IngredientList).where(IngredientList.product_id.in_(ids))
        )
    }
    rows: dict[UUID, list[ProductIngredient]] = {product_id: [] for product_id in ids}
    for row in session.scalars(
        select(ProductIngredient)
        .where(ProductIngredient.product_id.in_(ids))
        .order_by(ProductIngredient.product_id, ProductIngredient.position)
    ):
        rows[row.product_id].append(row)
    return Result(
        [Found(p, lists[p.id], rows[p.id]) for p in products],
        total or 0,
        unverified or 0,
    )
