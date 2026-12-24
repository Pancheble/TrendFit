from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import ColumnElement, func, select, type_coerce
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import selectinload

from app.catalog.models import Product, ProductSize
from app.contract import Attributes, Category, ColorName, ProductKind
from app.db import SessionDep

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


class Sort(StrEnum):
    # ponytail: 행동 기록이 아직 없어 인기순은 최신순과 같다. 랭킹이 생기면 바꾼다
    POPULAR = "popular"
    NEW = "new"
    PRICE_ASC = "price_asc"
    DISCOUNT = "discount"


ORDER: dict[Sort, tuple[ColumnElement[Any], ...]] = {
    Sort.POPULAR: (),
    Sort.NEW: (),
    Sort.PRICE_ASC: (Product.price.asc(),),
    Sort.DISCOUNT: (
        func.coalesce(1 - Product.price * 1.0 / Product.list_price, 0).desc(),
    ),
}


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

    products = session.scalars(
        select(Product)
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
    return ProductList(
        items=[ProductOut.model_validate(p) for p in products],
        total=total or 0,
        brands=[b for b in brands if b is not None],
    )
