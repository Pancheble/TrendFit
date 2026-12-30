from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import selectinload

from app.catalog.models import Product, visible
from app.catalog.router import ProductOut
from app.contract import Gender, SkinType
from app.db import SessionDep
from app.reco.log import record
from app.reco.models import ActionKind, Home
from app.shop.auth import (
    CurrentUser,
    SessionCookie,
    count_attempt,
    end_session,
    hasher,
    start_session,
    verify_password,
)
from app.shop.consent import require_consent
from app.shop.models import (
    BodyMeasurements,
    ConsentKind,
    LoginAttempt,
    User,
    WishlistItem,
)

router = APIRouter(tags=["shop"])

Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        max_length=254,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    ),
]


class Login(BaseModel):
    email: Email
    password: Annotated[SecretStr, Field(max_length=128)]


class Signup(Login):
    password: Annotated[SecretStr, Field(min_length=8, max_length=128)]


class Me(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str


class Error(BaseModel):
    detail: str


def errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {code: {"model": Error} for code in codes}


@router.post("/signup", status_code=201, responses=errors(400))
def signup(
    body: Signup,
    session: SessionDep,
    response: Response,
    token: SessionCookie = None,
) -> Me:
    user_id = session.scalar(
        insert(User)
        .values(
            email=body.email,
            password_hash=hasher.hash(body.password.get_secret_value()),
        )
        .on_conflict_do_nothing(index_elements=[User.email])
        .returning(User.id)
    )
    if user_id is None:
        # 이미 있는 이메일이라고 알려 주지 않는다
        raise HTTPException(400, "가입할 수 없어요. 입력한 내용을 확인해 주세요")
    user = session.get_one(User, user_id)
    start_session(session, response, user, token)
    return Me.model_validate(user)


@router.post("/login", responses=errors(401, 429))
def login(
    body: Login,
    session: SessionDep,
    response: Response,
    token: SessionCookie = None,
) -> Me:
    if not count_attempt(session, body.email):
        raise HTTPException(
            429, "여러 번 틀려서 잠시 막혔어요. 10분 뒤에 다시 해 주세요"
        )
    user = session.scalar(select(User).where(User.email == body.email))
    if not verify_password(user, body.password.get_secret_value()) or not user:
        raise HTTPException(401, "이메일이나 비밀번호가 맞지 않아요")
    session.execute(delete(LoginAttempt).where(LoginAttempt.email == body.email))
    start_session(session, response, user, token)
    return Me.model_validate(user)


@router.post("/logout", status_code=204)
def logout(
    session: SessionDep, response: Response, token: SessionCookie = None
) -> None:
    end_session(session, response, token)


@router.get("/me", responses=errors(401))
def me(user: CurrentUser) -> Me:
    return Me.model_validate(user)


Cm = Annotated[float | None, Field(ge=10, le=250)]


class MyMeasurements(BaseModel):
    """내 치수(cm). 어깨너비만 너비이고 나머지는 둘레다."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    shoulder: Cm = None
    chest: Cm = None
    waist: Cm = None
    hip: Cm = None
    thigh: Cm = None


# 대상 회원은 로그인 세션에서만 정한다. 남의 것을 고를 방법이 없다
@router.get("/me/measurements", responses=errors(401))
def get_measurements(user: CurrentUser, session: SessionDep) -> MyMeasurements:
    saved = session.get(BodyMeasurements, user.id)
    return MyMeasurements.model_validate(saved) if saved else MyMeasurements()


# 저장만 동의가 필요하다. 읽기와 지우기는 동의 없이도 된다
@router.put("/me/measurements", responses=errors(401, 403))
def put_measurements(
    body: MyMeasurements, user: CurrentUser, session: SessionDep
) -> MyMeasurements:
    require_consent(session, user.id, ConsentKind.BODY)
    values = body.model_dump()
    session.execute(
        insert(BodyMeasurements)
        .values(user_id=user.id, **values)
        .on_conflict_do_update(index_elements=["user_id"], set_=values)
    )
    session.commit()
    return body


@router.delete("/me/measurements", status_code=204, responses=errors(401))
def delete_measurements(
    user: CurrentUser, session: SessionDep, keep_body: bool = False
) -> None:
    """keep_body면 상품 화면의 치수(cm)만 지운다. 키, 몸무게, 신발은 남긴다.

    피부 타입은 치수가 아니라서 어느 쪽이든 남긴다. DELETE /me/skin-type이 지운다.
    """
    empty = dict.fromkeys(MyMeasurements.model_fields)
    if not keep_body:
        empty |= dict.fromkeys(("height_cm", "weight_kg", "shoe_mm"))
    session.execute(
        update(BodyMeasurements)
        .where(BodyMeasurements.user_id == user.id)
        .values(empty)
    )
    session.commit()


class MySkinType(BaseModel):
    skin_type: SkinType | None  # null이면 고르지 않았다


class PickSkinType(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skin_type: SkinType


# 피부 타입. 치수와 같은 신체 정보라 저장만 동의가 필요하다
@router.get("/me/skin-type", responses=errors(401))
def get_skin_type(user: CurrentUser, session: SessionDep) -> MySkinType:
    saved = session.get(BodyMeasurements, user.id)
    return MySkinType(skin_type=saved.skin_type if saved else None)


@router.put("/me/skin-type", responses=errors(401, 403))
def put_skin_type(
    body: PickSkinType, user: CurrentUser, session: SessionDep
) -> MySkinType:
    require_consent(session, user.id, ConsentKind.BODY)
    values = body.model_dump()
    session.execute(
        insert(BodyMeasurements)
        .values(user_id=user.id, **values)
        .on_conflict_do_update(index_elements=["user_id"], set_=values)
    )
    session.commit()
    return MySkinType(skin_type=body.skin_type)


@router.delete("/me/skin-type", status_code=204, responses=errors(401))
def delete_skin_type(user: CurrentUser, session: SessionDep) -> None:
    session.execute(
        update(BodyMeasurements)
        .where(BodyMeasurements.user_id == user.id)
        .values(skin_type=None)
    )
    session.commit()


class ClothesFor(BaseModel):
    """추천받을 옷. 사람의 성별을 묻는 것이 아니다. null이면 가리지 않는다."""

    model_config = ConfigDict(extra="forbid")

    clothes_for: Literal[Gender.MALE, Gender.FEMALE] | None


@router.get("/me/clothes-for", responses=errors(401))
def get_clothes_for(user: CurrentUser) -> ClothesFor:
    return ClothesFor.model_validate({"clothes_for": user.clothes_for})


@router.put("/me/clothes-for", responses=errors(401))
def put_clothes_for(
    body: ClothesFor, user: CurrentUser, session: SessionDep
) -> ClothesFor:
    """추천에만 쓴다. 목록과 검색은 거르지 않는다."""
    if user.clothes_for != body.clothes_for:
        user.clothes_for = body.clothes_for
        # 다음 배치가 홈을 다시 만든다. 그때까지는 읽을 때 반대쪽 옷을 뺀다
        session.execute(update(Home).where(Home.user_id == user.id).values(stale=True))
    session.commit()
    return body


# 찜. 대상 회원은 로그인 세션에서만 정한다
@router.get("/me/wishlist", responses=errors(401))
def get_wishlist(user: CurrentUser, session: SessionDep) -> list[ProductOut]:
    products = session.scalars(
        select(Product)
        .join(WishlistItem, WishlistItem.product_id == Product.id)
        .where(WishlistItem.user_id == user.id, visible())
        .options(selectinload(Product.sizes))
        .order_by(WishlistItem.created_at.desc(), Product.id)
    )
    return [ProductOut.model_validate(p) for p in products]


@router.put("/me/wishlist/{product_id}", status_code=204, responses=errors(401, 404))
def add_wish(product_id: UUID, user: CurrentUser, session: SessionDep) -> None:
    product = session.get(Product, product_id)
    if product is None or not product.visible:
        raise HTTPException(404, "없는 상품이에요")
    added = session.scalar(
        insert(WishlistItem)
        .values(user_id=user.id, product_id=product_id)
        .on_conflict_do_nothing()
        .returning(WishlistItem.product_id)
    )
    if added:  # 이미 찜한 상품이면 남기지 않는다
        record(session, user.id, ActionKind.WISH, product_id)
    session.commit()


@router.delete("/me/wishlist/{product_id}", status_code=204, responses=errors(401))
def remove_wish(product_id: UUID, user: CurrentUser, session: SessionDep) -> None:
    removed = session.scalar(
        delete(WishlistItem)
        .where(WishlistItem.user_id == user.id, WishlistItem.product_id == product_id)
        .returning(WishlistItem.product_id)
    )
    if removed:
        record(session, user.id, ActionKind.UNWISH, product_id)
    session.commit()
