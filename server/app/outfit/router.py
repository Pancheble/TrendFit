"""코디 보기, 저장, 한 번에 담기. 총액은 늘 상품의 지금 가격으로 계산한다."""

from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Select, delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app.catalog.models import Product
from app.catalog.router import ProductOut, SizeOut
from app.db import SessionDep
from app.order.router import Cart, put_in_cart, read_cart
from app.outfit.models import Outfit, OutfitItem, OutfitSave
from app.shop.auth import CurrentUser
from app.shop.router import errors

router = APIRouter(tags=["outfit"])


class OutfitProduct(ProductOut):
    sizes: list[SizeOut]


class OutfitOut(BaseModel):
    id: UUID
    name: str
    items: list[OutfitProduct]  # 칸은 attributes.category다
    total: int  # 모든 상품
    available_total: int  # 품절을 뺀 합. 한 번에 담으면 이만큼 담긴다


class AddOutfit(BaseModel):
    model_config = ConfigDict(extra="forbid")  # 가격 같은 값을 받지 않는다

    sizes: dict[UUID, str]  # 상품 ID → 고른 사이즈
    skip_sold_out: bool = False


def with_items(query: Select[Outfit]) -> Select[Outfit]:
    return query.options(
        selectinload(Outfit.items)
        .selectinload(OutfitItem.product)
        .selectinload(Product.sizes)
    )


def out(outfit: Outfit) -> OutfitOut:
    products = [item.product for item in outfit.items]
    return OutfitOut(
        id=outfit.id,
        name=outfit.name,
        items=[OutfitProduct.model_validate(p) for p in products],
        total=sum(p.price for p in products),
        available_total=sum(p.price for p in products if p.stock > 0),
    )


def find(session: Session, outfit_id: UUID) -> Outfit:
    outfit = session.scalar(with_items(select(Outfit).where(Outfit.id == outfit_id)))
    if outfit is None:
        raise HTTPException(404, "없는 코디예요")
    return outfit


@router.get("/outfits")
def list_outfits(session: SessionDep) -> list[OutfitOut]:
    query = with_items(select(Outfit).order_by(Outfit.position, Outfit.name))
    return [out(outfit) for outfit in session.scalars(query)]


@router.get("/outfits/{outfit_id}", responses=errors(404))
def get_outfit(outfit_id: UUID, session: SessionDep) -> OutfitOut:
    return out(find(session, outfit_id))


@router.post("/outfits/{outfit_id}/cart", responses=errors(401, 404, 409))
def add_outfit_to_cart(
    outfit_id: UUID, body: AddOutfit, user: CurrentUser, session: SessionDep
) -> Cart:
    """상품마다 하나씩 담는다. 하나라도 담을 수 없으면 아무것도 담지 않는다."""
    products = [item.product for item in find(session, outfit_id).items]
    available = [p for p in products if p.stock > 0]
    if len(available) < len(products) and not body.skip_sold_out:
        raise HTTPException(409, "품절 상품이 있어요. 어떻게 할지 골라 주세요")
    if not available:
        raise HTTPException(409, "모든 상품이 품절이에요")
    # 잠그는 순서를 같게 해서 동시에 담아도 교착하지 않는다
    for product in sorted(available, key=lambda p: p.id):
        size = body.sizes.get(product.id)
        if size is None:
            raise HTTPException(409, f"{product.name}의 사이즈를 골라 주세요")
        try:
            put_in_cart(session, user.id, product.id, size, 1)
        except HTTPException as error:  # commit하지 않아 앞에서 담은 것도 되돌아간다
            raise HTTPException(
                error.status_code, f"{product.name}: {error.detail}"
            ) from None
    session.commit()
    return read_cart(session, user.id)


# 저장한 코디. 대상 회원은 로그인 세션에서만 정한다
@router.get("/me/outfits", responses=errors(401))
def get_saved_outfits(user: CurrentUser, session: SessionDep) -> list[OutfitOut]:
    query = with_items(
        select(Outfit)
        .join(OutfitSave, OutfitSave.outfit_id == Outfit.id)
        .where(OutfitSave.user_id == user.id)
        .order_by(OutfitSave.created_at.desc(), Outfit.id)
    )
    return [out(outfit) for outfit in session.scalars(query)]


@router.put("/me/outfits/{outfit_id}", status_code=204, responses=errors(401, 404))
def save_outfit(outfit_id: UUID, user: CurrentUser, session: SessionDep) -> None:
    if session.get(Outfit, outfit_id) is None:
        raise HTTPException(404, "없는 코디예요")
    session.execute(
        insert(OutfitSave)
        .values(user_id=user.id, outfit_id=outfit_id)
        .on_conflict_do_nothing()
    )
    session.commit()


@router.delete("/me/outfits/{outfit_id}", status_code=204, responses=errors(401))
def unsave_outfit(outfit_id: UUID, user: CurrentUser, session: SessionDep) -> None:
    session.execute(
        delete(OutfitSave).where(
            OutfitSave.user_id == user.id, OutfitSave.outfit_id == outfit_id
        )
    )
    session.commit()
