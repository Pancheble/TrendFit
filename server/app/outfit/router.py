"""코디 보기, 저장, 한 번에 담기. 총액은 늘 상품의 지금 가격으로 계산한다."""

from collections.abc import Collection
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Select, delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app.catalog.models import Product, visible
from app.catalog.router import ProductOut, SizeOut
from app.db import SessionDep
from app.order.router import AddLook, Cart, put_look_in_cart
from app.outfit.compose import PARTS, CannotCompose, recommend
from app.outfit.edit import Option, edit, products_of, save
from app.outfit.listen import Heard, Want, understand
from app.outfit.models import Outfit, OutfitItem, OutfitSave
from app.reco.router import remake_home
from app.shop.auth import CurrentUser, OptionalUser
from app.shop.models import User
from app.shop.router import errors
from app.trend.related import keywords_of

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


class ComposedProduct(OutfitProduct):
    # 이 상품이 어느 유행하는 키워드의 관련 상품인지. 유행이 아니거나 고정했으면 null
    trend: str | None


class ComposedOut(BaseModel):
    """지금 만든 코디. 저장해 둔 것이 아니라 이름과 번호가 없다."""

    items: list[ComposedProduct]
    total: int  # 가격을 아는 모든 상품. 고정한 상품은 가격 정보가 없을 수 있다
    available_total: int  # 품절을 뺀 합. 고정한 상품은 품절일 수 있다


ItemIds = Annotated[list[UUID], Field(max_length=20)]


class Talk(BaseModel):
    """지금 코디와 한 말. 서버는 대화를 기억하지 않아 화면이 늘 함께 보낸다."""

    model_config = ConfigDict(extra="forbid")

    items: ItemIds  # 원래 코디와 같은 순서
    pinned: ItemIds = []  # items 가운데 고정한 상품
    budget: Annotated[int, Field(ge=1)] | None = None  # 코디 전체의 총액
    seen: Annotated[set[UUID], Field(max_length=500)] = set()
    said: Annotated[str, Field(max_length=200)] = ""
    # 조건을 풀겠다고 고른 options의 것. 있으면 said 대신 쓴다
    wants: Annotated[list[Want], Field(max_length=len(PARTS))] = []


class Changed(BaseModel):
    """원래 코디에서 바뀐 상품."""

    before: OutfitProduct
    after: UUID


class TalkOut(BaseModel):
    items: list[OutfitProduct]
    pinned: list[UUID]
    budget: int | None
    total: int
    available_total: int
    changed: list[Changed]
    reply: str
    options: list[Option]  # 있으면 어느 조건을 풀지 묻는 것이다. 아직 바꾸지 않았다


class Edited(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID  # 화면이 만든다. 같은 요청이 다시 와도 코디는 하나다
    items: ItemIds


def with_items(query: Select[Outfit]) -> Select[Outfit]:
    """상품까지 읽는다. 보이지 않는 상품이 하나라도 든 코디는 없는 것으로 친다."""
    hidden = Outfit.items.any(OutfitItem.product.has(~visible()))
    return query.where(~hidden).options(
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


def find(session: Session, outfit_id: UUID, user: User | None) -> Outfit:
    """남이 고친 코디는 없는 것과 똑같이 답한다."""
    outfit = session.scalar(with_items(select(Outfit).where(Outfit.id == outfit_id)))
    if outfit is None or (outfit.user_id and outfit.user_id != (user and user.id)):
        raise HTTPException(404, "없는 코디예요")
    return outfit


@router.get("/outfits")
def list_outfits(session: SessionDep) -> list[OutfitOut]:
    """미리 묶은 코디. 회원이 고쳐 저장한 것은 저장한 코디에만 나온다."""
    query = with_items(
        select(Outfit)
        .where(Outfit.user_id.is_(None))
        .order_by(Outfit.position, Outfit.name)
    )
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
    return composed(session, looks, body.pinned)


def composed(
    session: Session, looks: list[list[Product]], pinned: Collection[UUID]
) -> list[ComposedOut]:
    """`recommend`의 답을 화면에 줄 모양으로 바꾼다. 대화로 부른 코디도 쓴다."""
    # 고정한 상품은 유행이라서 고른 것이 아니다
    chosen = {p.id for products in looks for p in products} - set(pinned)
    trends = keywords_of(session, chosen)
    return [
        ComposedOut(
            items=[
                ComposedProduct(
                    **OutfitProduct.model_validate(p).model_dump(),
                    trend=trends.get(p.id),
                )
                for p in products
            ],
            total=sum(p.price or 0 for p in products),
            available_total=sum(p.price or 0 for p in products if p.buyable),
        )
        for products in looks
    ]


@router.get("/outfits/{outfit_id}", responses=errors(404))
def get_outfit(outfit_id: UUID, session: SessionDep, user: OptionalUser) -> OutfitOut:
    return out(find(session, outfit_id, user))


def now_worn(session: Session, base: Outfit, ids: list[UUID]) -> list[Product]:
    if products := products_of(session, base, ids):
        return products
    raise HTTPException(409, "그 사이에 코디가 바뀌었어요. 다시 열어 주세요")


@router.post("/outfits/{outfit_id}/talk", responses=errors(404, 409))
def talk(
    outfit_id: UUID, body: Talk, session: SessionDep, user: OptionalUser
) -> TalkOut:
    """말로 코디를 고친다. 말한 칸만 바꾸고 고정한 상품은 바꾸지 않는다.

    저장하지 않고 행동도 남기지 않는다. 마음에 들면 `/edits`로 저장한다.
    """
    base = find(session, outfit_id, user)
    now = now_worn(session, base, body.items)
    if set(body.pinned) - set(body.items):
        raise HTTPException(409, "코디에 없는 상품은 고정할 수 없어요")
    answer = edit(
        session,
        user.id if user else None,
        now,
        pinned=body.pinned,
        budget=body.budget,
        seen=body.seen,
        heard=Heard(swaps=tuple(body.wants)) if body.wants else understand(body.said),
    )
    items = now_worn(session, base, answer.items)
    return TalkOut(
        **answer.model_dump(exclude={"items"}),
        items=[OutfitProduct.model_validate(p) for p in items],
        total=sum(p.price or 0 for p in items),
        available_total=sum(p.price or 0 for p in items if p.buyable),
        changed=[
            Changed(before=OutfitProduct.model_validate(old.product), after=p.id)
            for old, p in zip(base.items, items, strict=True)
            if old.product_id != p.id
        ],
    )


@router.post(
    "/outfits/{outfit_id}/edits", status_code=201, responses=errors(401, 404, 409)
)
def save_edited(
    outfit_id: UUID, body: Edited, user: CurrentUser, session: SessionDep
) -> OutfitOut:
    """고친 코디를 새 코디로 저장한다. 바꾼 칸은 이때 행동으로 남는다."""
    base = find(session, outfit_id, user)
    now = now_worn(session, base, body.items)
    if [p.id for p in now] == [item.product_id for item in base.items]:
        raise HTTPException(409, "바꾼 상품이 없어요")
    if not save(session, user.id, base, now, body.id):
        raise HTTPException(409, "이미 쓴 코디 번호예요")
    return out(find(session, body.id, user))


@router.post("/outfits/{outfit_id}/cart", responses=errors(401, 404, 409))
def add_outfit_to_cart(
    outfit_id: UUID, body: AddLook, user: CurrentUser, session: SessionDep
) -> Cart:
    """상품마다 하나씩 담는다. 하나라도 담을 수 없으면 아무것도 담지 않는다."""
    products = [item.product for item in find(session, outfit_id, user).items]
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
    find(session, outfit_id, user)
    session.execute(
        insert(OutfitSave)
        .values(user_id=user.id, outfit_id=outfit_id)
        .on_conflict_do_nothing()
    )
    session.commit()


@router.delete("/me/outfits/{outfit_id}", status_code=204, responses=errors(401))
def unsave_outfit(outfit_id: UUID, user: CurrentUser, session: SessionDep) -> None:
    gone = session.scalar(
        delete(OutfitSave)
        .where(OutfitSave.user_id == user.id, OutfitSave.outfit_id == outfit_id)
        .returning(OutfitSave.outfit_id)
    )
    if gone:  # 그 코디의 재킷에 맞춘 추천이 다음 배치에서 빠지게 한다
        remake_home(session, user.id)
    session.commit()
