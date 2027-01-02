from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import ColumnElement, func, select, type_coerce
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import selectinload

from app.catalog.marketplace import LABELS
from app.catalog.menu import MENUS, on_menu
from app.catalog.models import (
    Measurements,
    Product,
    ProductSize,
    Seller,
    visible,
)
from app.catalog.side import Side, on_side
from app.catalog.sources import SOURCES
from app.contract import (
    Attributes,
    ColorName,
    Gender,
    ProductKind,
    ShelfIn,
    categories_of,
)
from app.db import SessionDep
from app.reco.log import ViewFrom, record_view
from app.reco.models import Ranking, RankingRun
from app.shop.auth import OptionalUser

router = APIRouter(prefix="/products", tags=["catalog"])

PAGE_SIZE = 48
BRANDS = 40


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: ProductKind
    gender: Gender  # unknown은 확인하지 못한 것이다. 공용이 아니다
    name: str
    price: int | None  # null이면 가격 정보가 없고 살 수 없다
    list_price: int | None
    brand: str | None
    image_url: str | None
    attributes: Attributes
    stock: int  # 모든 사이즈의 재고 합. 0이면 품절이거나 모르는 것이다


class ProductList(BaseModel):
    items: list[ProductOut]
    total: int  # 조건에 맞는 상품 수
    real_total: int  # 그중 실제 상품. 가상 입점사 상품과 섞어 말하지 않는다
    # 브랜드 말고 다른 조건 중 카테고리, 세일에 맞는 브랜드. 많으면 파는 상품이 있는
    # 브랜드, 상품이 많은 브랜드 순서로 BRANDS개만 준다
    brands: list[str]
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


class SourceOut(BaseModel):
    """공급처에서 온 상품의 출처 표시. 라이선스가 화면에 보이라고 한 것이다."""

    label: str
    license: str
    license_url: str
    url: str  # 원본 상품의 주소. 지금은 없는 페이지일 수 있다
    fetched_on: date
    changes: str  # 우리가 고친 것


class ProductDetail(ProductOut):
    description: str
    stock_known: bool  # 아니면 stock이 0이어도 품절이 아니라 모르는 것이다
    detail_image_urls: list[str] = []
    source: SourceOut | None
    seller_name: str | None
    sizes: list[SizeOut]


NEW_BRANDS = 8  # 한 번에 주는 브랜드
IN_BRAND = 6  # 데스크톱 한 줄
ENOUGH = 3  # 이보다 적은 브랜드는 한 줄을 만들지 않는다


class BrandNew(BaseModel):
    brand: str
    items: list[ProductOut]


class NewByBrand(BaseModel):
    groups: list[BrandNew]
    next_offset: int | None  # null이면 더 없다


@router.get("/new-by-brand")
def new_by_brand(
    session: SessionDep,
    clothes_for: Side = None,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> NewByBrand:
    """브랜드마다 새로 들어온 상품. 새 상품이 들어온 브랜드부터다."""
    filters = [visible(), on_side(clothes_for), Product.image_url.is_not(None)]
    brands = session.scalars(
        select(Product.brand)
        .where(*filters, Product.brand.is_not(None))
        .group_by(Product.brand)
        .having(func.count() >= ENOUGH)
        .order_by(func.max(Product.created_at).desc(), Product.brand)
        .offset(offset)
        .limit(NEW_BRANDS + 1)
    ).all()
    groups = [
        BrandNew(
            brand=brand,
            items=[
                ProductOut.model_validate(p)
                for p in session.scalars(
                    select(Product)
                    .where(*filters, Product.brand == brand)
                    .options(selectinload(Product.sizes))
                    .order_by(Product.created_at.desc(), Product.id)
                    .limit(IN_BRAND)
                )
            ],
        )
        for brand in brands[:NEW_BRANDS]
        if brand is not None
    ]
    more = len(brands) > NEW_BRANDS
    return NewByBrand(groups=groups, next_offset=offset + NEW_BRANDS if more else None)


@router.get("")
def list_products(
    session: SessionDep,
    category: ShelfIn | None = None,
    # 화면 메뉴의 대분류(top)나 소분류(top.hoodie). menu.py
    menu: str | None = None,
    brand: str | None = None,
    color: ColorName | None = None,
    min_price: Annotated[int | None, Query(ge=0)] = None,
    max_price: Annotated[int | None, Query(ge=0)] = None,
    in_stock: bool = False,
    sale: bool = False,
    ranked: bool = False,  # 랭킹에 든 상품만
    # 그쪽 옷과 공용 옷만. 고르지 않으면 거르지 않는다
    clothes_for: Literal[Gender.MALE, Gender.FEMALE] | None = None,
    sort: Sort = Sort.POPULAR,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProductList:
    attributes = type_coerce(Product.attributes, JSONB)
    scope = [visible()]
    if category:
        scope.append(attributes["category"].astext.in_(categories_of(category)))
    if menu:
        if menu not in MENUS:
            raise HTTPException(422, "없는 메뉴예요")
        scope.append(on_menu(menu))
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
    if clothes_for:
        filters.append(Product.gender.in_([clothes_for, Gender.UNISEX]))
    if ranked:
        filters.append(Product.id.in_(select(Ranking.product_id)))

    products = session.scalars(
        select(Product)
        .outerjoin(Ranking, Ranking.product_id == Product.id)
        .where(*filters)
        .options(selectinload(Product.sizes))
        .order_by(
            *ORDER[sort],
            # 살 수 없는 상품은 뒤에. 옛 자료라 신상에서도 앞에 두지 않는다
            Product.price.is_(None),
            Product.created_at.desc(),
            Product.id,
        )
        .offset(offset)
        .limit(PAGE_SIZE)
    )
    total, real_total = session.execute(
        select(
            func.count(), func.count().filter(Product.kind == ProductKind.REAL)
        ).where(*filters)
    ).one()
    brands = session.scalars(
        select(Product.brand)
        .where(*scope, Product.brand.is_not(None))
        .group_by(Product.brand)
        .order_by(func.count(Product.price).desc(), func.count().desc(), Product.brand)
        .limit(BRANDS)
    )
    run = session.get(RankingRun, 1)
    return ProductList(
        items=[ProductOut.model_validate(p) for p in products],
        total=total,
        real_total=real_total,
        brands=sorted(b for b in brands if b is not None),
        ranked_at=run.computed_at if run else None,
    )


@router.get("/{product_id}", responses={404: {"description": "없는 상품"}})
def get_product(
    product_id: UUID,
    session: SessionDep,
    user: OptionalUser,
    viewed_from: Annotated[ViewFrom | None, Query(alias="from")] = None,
    position: Annotated[int | None, Query(ge=1, le=100_000)] = None,
) -> ProductDetail:
    """from과 position은 어디서 몇 번째를 눌렀는지다. 조회 기록에만 쓴다."""
    product = session.get(Product, product_id)
    if product is None or not product.visible:
        raise HTTPException(404, "없는 상품이에요")
    seller = product.seller_id and session.get(Seller, product.seller_id)
    source = SOURCES.get(product.source) if product.source else None
    marketplace = LABELS.get(product.source) if product.source else None
    detail = ProductDetail(
        **ProductOut.model_validate(product).model_dump(),
        description=product.description,
        stock_known=product.stock_known,
        detail_image_urls=product.detail_image_urls,
        source=SourceOut(
            label=source.label,
            license=product.license or source.license,
            license_url=source.license_url,
            url=product.source_url or source.home_url,
            fetched_on=product.fetched_on or product.created_at.date(),
            changes=source.changes,
        )
        if source
        else None,
        seller_name=seller.name if seller else None,
        sizes=[SizeOut.model_validate(s) for s in product.sizes],
    )
    if marketplace and product.source_url:
        detail.source = SourceOut(
            label=marketplace,
            license="",
            license_url="",
            url=product.source_url,
            fetched_on=product.fetched_on or product.created_at.date(),
            changes="상품 상세 페이지에서 상품 정보와 대표 이미지 주소를 가져왔어요.",
        )
    # 누구인지 모르는 조회는 남기지 않는다
    if user:
        record_view(session, user.id, product_id, viewed_from, position)
    return detail
