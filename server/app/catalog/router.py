from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.catalog.models import Measurements, Product, Seller
from app.contract import Attributes, ProductKind
from app.db import SessionDep

router = APIRouter(prefix="/products", tags=["catalog"])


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


class ProductList(BaseModel):
    items: list[ProductOut]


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
def list_products(session: SessionDep) -> ProductList:
    # ponytail: 최신 50개만. 필터, 정렬, 다음 쪽은 #39에서 붙인다
    products = session.scalars(
        select(Product)
        .where(Product.kind != ProductKind.SYNTHETIC)
        .order_by(Product.created_at.desc(), Product.id)
        .limit(50)
    )
    return ProductList(items=[ProductOut.model_validate(p) for p in products])


@router.get("/{product_id}", responses={404: {"description": "없는 상품"}})
def get_product(product_id: UUID, session: SessionDep) -> ProductDetail:
    product = session.get(Product, product_id)
    if product is None or product.kind == ProductKind.SYNTHETIC:
        raise HTTPException(404, "없는 상품이에요")
    seller = product.seller_id and session.get(Seller, product.seller_id)
    return ProductDetail(
        **ProductOut.model_validate(product).model_dump(),
        description=product.description,
        seller_name=seller.name if seller else None,
        sizes=[SizeOut.model_validate(s) for s in product.sizes],
    )
