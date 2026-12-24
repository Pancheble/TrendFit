from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.catalog.models import Product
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
