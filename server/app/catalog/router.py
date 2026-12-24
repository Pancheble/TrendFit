from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import ColumnElement, func, select, type_coerce
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import selectinload

from app.catalog.models import Measurements, Product, ProductSize, Seller
from app.contract import Attributes, Category, ColorName, ProductKind
from app.db import SessionDep
from app.reco.log import record_view
from app.reco.models import Ranking, RankingRun
from app.shop.auth import OptionalUser

router = APIRouter(prefix="/products", tags=["catalog"])

PAGE_SIZE = 48


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: ProductKind
    name: str
    price: int
    list_price: int | None
    brand: str | None
    image_url: str | None
    attributes: Attributes
    stock: int  # 모든 사이즈의 재고 합. 0이면 품절이다


class ProductList(BaseModel):
    items: list[ProductOut]
    total: int  # 조건에 맞는 상품 수
    brands: list[str]  # 브랜드 말고 다른 조건 중 카테고리, 세일에 맞는 브랜드
    ranked_at: datetime | None  # 랭킹을 마지막으로 만든 때. 한 번도 없으면 null


class Sort(StrEnum):
    # 랭킹 순서. 점수가 없는 상품은 뒤에 최신순으로 온다
    POPULAR = "popular"
    NEW = "new"
    PRICE_ASC = "price_asc"
    DISCOUNT = "discount"


ORDER: dict[Sort, tuple[ColumnElement[Any], ...]] = {
    Sort.POPULAR: (Ranking.score.desc().nulls_last(),),
    Sort.NEW: (),
    Sort.PRICE_ASC: (Product.price.asc(),),
    Sort.DISCOUNT: (
        func.coalesce(1 - Product.price * 1.0 / Product.list_price, 0).desc(),
    ),
}


class SizeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    size: str
    stock: int
    measurements: Measurements | None


class ProductDetail(ProductOut):
    description: str
    seller_name: str | None
    sizes: list[SizeOut]


@router.get("")
def list_products(
    session: SessionDep,
    category: Category | None = None,
    brand: str | None = None,
    color: ColorName | None = None,
    min_price: Annotated[int | None, Query(ge=0)] = None,
    max_price: Annotated[int | None, Query(ge=0)] = None,
    in_stock: bool = False,
    sale: bool = False,
    ranked: bool = False,  # 랭킹에 든 상품만
    sort: Sort = Sort.POPULAR,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProductList:
    attributes = type_coerce(Product.attributes, JSONB)
    scope = [Product.kind != ProductKind.SYNTHETIC]
    if category:
        scope.append(attributes["category"].astext == category)
    if sale:
        scope.append(Product.list_price > Product.price)

    filters = list(scope)
    if brand:
        filters.append(Product.brand == brand)
    if color:
        filters.append(attributes[("color", "name")].astext == color)
    if min_price is not None:
        filters.append(Product.price >= min_price)
    if max_price is not None:
        filters.append(Product.price <= max_price)
    if in_stock:
        filters.append(Product.sizes.any(ProductSize.stock > 0))
    if ranked:
        filters.append(Product.id.in_(select(Ranking.product_id)))

    products = session.scalars(
        select(Product)
        .outerjoin(Ranking, Ranking.product_id == Product.id)
        .where(*filters)
        .options(selectinload(Product.sizes))
        .order_by(*ORDER[sort], Product.created_at.desc(), Product.id)
        .offset(offset)
        .limit(PAGE_SIZE)
    )
    total = session.scalar(select(func.count()).select_from(Product).where(*filters))
    brands = session.scalars(
        select(Product.brand)
        .where(*scope, Product.brand.is_not(None))
        .distinct()
        .order_by(Product.brand)
    )
    run = session.get(RankingRun, 1)
    return ProductList(
        items=[ProductOut.model_validate(p) for p in products],
        total=total or 0,
        brands=[b for b in brands if b is not None],
        ranked_at=run.computed_at if run else None,
    )


@router.get("/{product_id}", responses={404: {"description": "없는 상품"}})
def get_product(
    product_id: UUID, session: SessionDep, user: OptionalUser
) -> ProductDetail:
    product = session.get(Product, product_id)
    if product is None or product.kind == ProductKind.SYNTHETIC:
        raise HTTPException(404, "없는 상품이에요")
    seller = product.seller_id and session.get(Seller, product.seller_id)
    detail = ProductDetail(
        **ProductOut.model_validate(product).model_dump(),
        description=product.description,
        seller_name=seller.name if seller else None,
        sizes=[SizeOut.model_validate(s) for s in product.sizes],
    )
    # 누구인지 모르는 조회는 남기지 않는다
    if user:
        record_view(session, user.id, product_id)
    return detail
