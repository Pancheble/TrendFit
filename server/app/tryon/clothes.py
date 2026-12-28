"""렌즈로 넣은 내 옷. 가진 옷이지만 파는 상품이 아니라서 상품 표와 따로 둔다.

그래서 상품 목록, 랭킹, 추천, 검색, 코디 조합의 후보에 나올 수 없다. 사진을 받고
지우는 방식은 내 사진(person.py)과 같은 함수를 쓴다.
"""

from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contract import ColorName
from app.db import SessionDep
from app.shop.auth import CurrentUser
from app.shop.models import User
from app.shop.router import errors
from app.tryon import lens, storage
from app.tryon.lens import ClothingSlot, LensReading
from app.tryon.models import Clothing
from app.tryon.person import private, received, upload

router = APIRouter(prefix="/me/clothes", tags=["tryon"])

Raw = Annotated[bytes, Depends(upload)]


class ClothingOut(BaseModel):
    id: UUID
    slot: ClothingSlot
    color: ColorName | None
    photo_url: str
    expires_at: datetime  # 이때 사진과 함께 지워진다

    @classmethod
    def of(cls, mine: Clothing) -> Self:
        return cls.model_validate(
            {
                "id": mine.id,
                "slot": mine.slot,
                "color": mine.color,
                "photo_url": f"/api/me/clothes/{mine.id}/photo",
                "expires_at": mine.created_at + storage.LIFETIME,
            }
        )


def find_clothing(
    session: Session, user: User, clothing_id: UUID, *, lock: bool = False
) -> Clothing:
    """남의 것과 기간이 지난 것은 없는 것과 똑같이 답한다."""
    query = select(Clothing).where(
        Clothing.id == clothing_id,
        Clothing.user_id == user.id,
        storage.fresh(Clothing),
    )
    mine = session.scalar(
        query.with_for_update(read=True, key_share=True) if lock else query
    )
    if mine is None:
        raise HTTPException(404, "없는 옷이에요")
    return mine


@router.post("/read", responses=errors(401, 403, 413, 415))
def read_clothes(raw: Raw, user: CurrentUser, session: SessionDep) -> LensReading:
    """사진에서 옷을 알아본다. 사진은 저장하지 않는다."""
    return lens.read(received(session, user, raw))


@router.post("", status_code=201, responses=errors(401, 403, 413, 415))
def add_clothing(
    raw: Raw,
    slot: ClothingSlot,
    user: CurrentUser,
    session: SessionDep,
    color: ColorName | None = None,
) -> ClothingOut:
    """사용자가 확인하고 고친 종류와 색으로 등록한다."""
    sealed = storage.seal(received(session, user, raw))
    mine = Clothing(user_id=user.id, slot=slot, color=color, data=sealed)
    session.add(mine)
    session.commit()
    return ClothingOut.of(mine)


@router.get("", responses=errors(401))
def list_clothes(user: CurrentUser, session: SessionDep) -> list[ClothingOut]:
    """마지막에 넣은 것부터."""
    clothes = session.scalars(
        select(Clothing)
        .where(Clothing.user_id == user.id, storage.fresh(Clothing))
        .order_by(Clothing.created_at.desc(), Clothing.id)
    )
    return [ClothingOut.of(mine) for mine in clothes]


@router.get("/{clothing_id}/photo", response_class=Response, responses=errors(401, 404))
def get_clothing_photo(
    clothing_id: UUID, user: CurrentUser, session: SessionDep
) -> Response:
    mine = find_clothing(session, user, clothing_id)
    return private(storage.unseal(mine.data), "image/jpeg")


@router.delete("/{clothing_id}", status_code=204, responses=errors(401))
def delete_clothing(clothing_id: UUID, user: CurrentUser, session: SessionDep) -> None:
    """옷과 사진, 그 옷을 입혀 만든 결과를 바로 지운다. 이미 없으면 그대로 둔다."""
    storage.delete_clothes(
        session, Clothing.id == clothing_id, Clothing.user_id == user.id
    )
    session.commit()
