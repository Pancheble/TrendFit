"""코디 보기, 저장, 한 번에 담기. 총액은 늘 상품의 지금 가격으로 계산한다."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Select, delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app.catalog.models import Product
from app.catalog.router import ProductOut, SizeOut
from app.db import SessionDep
from app.order.router import AddLook, Cart, put_look_in_cart
from app.outfit.compose import PARTS, CannotCompose, recommend
from app.outfit.models import Outfit, OutfitItem, OutfitSave
from app.shop.auth import CurrentUser, OptionalUser
from app.shop.router import errors

router = APIRouter(tags=["outfit"])


class OutfitProduct(ProductOut):
    sizes: list[SizeOut]


class OutfitOut(BaseModel):
    id: UUID
    name: str
    items: list[OutfitProduct]  # 칸은 attributes.category다
    total: int  # 가격을 아는 모든 상품
    available_total: int  # 품절을 뺀 합. 한 번에 담으면 이만큼 담긴다


class Compose(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # 그대로 둘 상품. 부위마다 하나까지다
    pinned: Annotated[list[UUID], Field(max_length=len(PARTS))] = []
    budget: Annotated[int, Field(ge=1)] | None = None  # 고정한 상품까지 더한 총액
    # 이미 본 상품. 다시 추천할 때 되도록 뺀다
    seen: Annotated[set[UUID], Field(max_length=500)] = set()


class ComposedOut(BaseModel):
    """지금 만든 코디. 저장해 둔 것이 아니라 이름과 번호가 없다."""

    items: list[OutfitProduct]
    total: int  # 가격을 아는 모든 상품. 고정한 상품은 가격 정보가 없을 수 있다
    available_total: int  # 품절을 뺀 합. 고정한 상품은 품절일 수 있다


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
        total=sum(p.price or 0 for p in products),
        available_total=sum(p.price or 0 for p in products if p.buyable),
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


@router.post("/outfits/compose", responses=errors(409))
def compose_outfits(
    body: Compose, session: SessionDep, user: OptionalUser
) -> list[ComposedOut]:
    """고정한 상품은 그대로 두고 나머지 부위를 채운 코디를 좋은 것부터 준다.

    점수는 고르는 데만 쓰고 돌려주지 않는다.
    """
    try:
        looks = recommend(
            session,
            user.id if user else None,
            pinned=body.pinned,
            budget=body.budget,
            seen=body.seen,
        )
    except CannotCompose as error:
        raise HTTPException(409, error.message) from None
    return [
        ComposedOut(
            items=[OutfitProduct.model_validate(p) for p in products],
            total=sum(p.price or 0 for p in products),
            available_total=sum(p.price or 0 for p in products if p.buyable),
        )
        for products in looks
    ]


@router.get("/outfits/{outfit_id}", responses=errors(404))
def get_outfit(outfit_id: UUID, session: SessionDep) -> OutfitOut:
    return out(find(session, outfit_id))


@router.post("/outfits/{outfit_id}/cart", responses=errors(401, 404, 409))
def add_outfit_to_cart(
    outfit_id: UUID, body: AddLook, user: CurrentUser, session: SessionDep
) -> Cart:
    """상품마다 하나씩 담는다. 하나라도 담을 수 없으면 아무것도 담지 않는다."""
    products = [item.product for item in find(session, outfit_id).items]
    return put_look_in_cart(session, user.id, products, body)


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
