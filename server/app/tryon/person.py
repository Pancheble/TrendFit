"""입어 보기에 쓰는 내 정보: 동의, 신체 정보, 내 사진, 가상 얼굴.

대상 회원은 로그인 세션에서만 정한다. 남의 것을 고를 방법이 없다.
파일 이름은 받지 않고, 사진 내용은 로그와 행동 기록에 남기지 않는다.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import SessionDep
from app.shop.auth import CurrentUser
from app.shop.models import BodyMeasurements, User
from app.shop.router import errors
from app.tryon import storage
from app.tryon.models import Consent, ConsentKind, Person, Photo

router = APIRouter(prefix="/me", tags=["tryon"])

# 문구를 바꾸면 version도 바꾼다. 그러면 다시 동의를 받는다
CONSENTS = {
    ConsentKind.BODY: (
        "2026-12-24",
        (
            "키, 몸무게, 신발 사이즈를 입어 보기에 쓰려고 저장해요. "
            "나만 볼 수 있고 언제든 지울 수 있어요."
        ),
    ),
    ConsentKind.PHOTO: (
        "2026-12-24",
        (
            "올린 사진과 그 사진으로 만든 이미지는 암호화해 저장하고 나만 볼 수 있어요. "
            "30일 동안 보관한 뒤 자동으로 지우고, 그 전에도 바로 지울 수 있어요. "
            "이미지를 만들 때는 편집할 사진을 외부 AI 서비스로 보내요. "
            "보낸 사진을 학습에 쓰는 서비스는 고르지 않아요."
        ),
    ),
}


class ConsentOut(BaseModel):
    kind: ConsentKind
    version: str
    text: str
    agreed: bool


class Agree(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ConsentKind
    version: str


class BodyProfile(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    height_cm: Annotated[float, Field(ge=100, le=250)]
    weight_kg: Annotated[float, Field(ge=25, le=300)]
    shoe_mm: Annotated[int, Field(ge=200, le=330)]


class Setup(BaseModel):
    consents: list[ConsentOut]
    body: BodyProfile | None  # null이면 아직 안 받았다
    person: Person | None  # 입어 보기에 쓸 모습. null이면 아직 안 골랐다
    photo_expires_at: datetime | None  # null이면 올린 사진이 없다


def agreed(session: Session, user_id: UUID, kind: ConsentKind) -> bool:
    return (
        session.scalar(
            select(Consent.id)
            .where(
                Consent.user_id == user_id,
                Consent.kind == kind,
                Consent.version == CONSENTS[kind][0],
            )
            .limit(1)
        )
        is not None
    )


def require_consent(session: Session, user_id: UUID, kind: ConsentKind) -> None:
    if not agreed(session, user_id, kind):
        raise HTTPException(403, "먼저 동의해 주세요")


def chosen(session: Session, user: User) -> tuple[Person | None, Photo | None]:
    """지금 쓰는 모습. 사진을 골랐는데 사진이 없어졌으면 안 고른 것이다."""
    person = Person(user.tryon_person) if user.tryon_person else None
    if person != Person.PHOTO:
        return person, None
    photo = storage.current_photo(session, user.id)
    return (person, photo) if photo else (None, None)


@router.get("/tryon-setup", responses=errors(401))
def get_setup(user: CurrentUser, session: SessionDep) -> Setup:
    saved = session.get(BodyMeasurements, user.id)
    photo = storage.current_photo(session, user.id)
    has_body = saved and None not in (saved.height_cm, saved.weight_kg, saved.shoe_mm)
    return Setup(
        consents=[
            ConsentOut(
                kind=kind,
                version=version,
                text=text,
                agreed=agreed(session, user.id, kind),
            )
            for kind, (version, text) in CONSENTS.items()
        ],
        body=BodyProfile.model_validate(saved) if has_body else None,
        person=chosen(session, user)[0],
        photo_expires_at=photo.created_at + storage.LIFETIME if photo else None,
    )


@router.post("/consents", status_code=204, responses=errors(401, 409))
def agree(body: Agree, user: CurrentUser, session: SessionDep) -> None:
    version, text = CONSENTS[body.kind]
    if body.version != version:
        raise HTTPException(409, "동의 내용이 바뀌었어요. 다시 확인해 주세요")
    if not agreed(session, user.id, body.kind):
        session.add(
            Consent(user_id=user.id, kind=body.kind, version=version, text=text)
        )
        session.commit()


# 지우기는 DELETE /api/me/measurements가 줄 전체를 지운다
@router.put("/body-profile", responses=errors(401, 403))
def put_body(body: BodyProfile, user: CurrentUser, session: SessionDep) -> BodyProfile:
    require_consent(session, user.id, ConsentKind.BODY)
    values = body.model_dump()
    session.execute(
        insert(BodyMeasurements)
        .values(user_id=user.id, **values)
        .on_conflict_do_update(index_elements=["user_id"], set_=values)
    )
    session.commit()
    return body


async def upload(request: Request, user: CurrentUser) -> bytes:
    """본문이 곧 파일이다. 한도를 넘으면 다 받지 않고 끊는다."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > storage.MAX_UPLOAD:
            raise HTTPException(413, "사진은 10MB까지 올릴 수 있어요")
    return bytes(data)


@router.put("/photo", status_code=204, responses=errors(401, 403, 413, 415))
def put_photo(
    raw: Annotated[bytes, Depends(upload)], user: CurrentUser, session: SessionDep
) -> None:
    """사진은 한 장이다. 새로 올리면 앞의 사진과 그 결과는 지운다."""
    require_consent(session, user.id, ConsentKind.PHOTO)
    try:
        jpeg = storage.clean(raw)
    except (ValueError, OSError):
        raise HTTPException(
            415, "JPG, PNG, WEBP 사진만 올릴 수 있어요. 너무 큰 사진도 안 돼요"
        ) from None
    sealed = storage.seal(jpeg)
    # 동시에 두 번 올려도 차례로 처리한다
    session.execute(select(User.id).where(User.id == user.id).with_for_update())
    storage.delete_photo(session, user.id)
    session.add(Photo(user_id=user.id, data=sealed))
    user.tryon_person = Person.PHOTO
    session.commit()


@router.get("/photo", response_class=Response, responses=errors(401, 404))
def get_photo(user: CurrentUser, session: SessionDep) -> Response:
    photo = storage.current_photo(session, user.id)
    if photo is None:
        raise HTTPException(404, "올린 사진이 없어요")
    return private(storage.unseal(photo.data), "image/jpeg")


@router.delete("/photo", status_code=204, responses=errors(401))
def delete_my_photo(user: CurrentUser, session: SessionDep) -> None:
    storage.delete_photo(session, user.id)
    session.commit()


def private(data: bytes, media_type: str | None) -> Response:
    return Response(
        data,
        media_type=media_type,
        headers={
            # 본인만 보는 이미지라 중간 캐시나 브라우저에 남기지 않는다
            "Cache-Control": "private, no-store",
            # SVG를 주소로 바로 열어도 스크립트가 돌지 않게 한다
            "Content-Security-Policy": "default-src 'none'; img-src data:",
            "X-Content-Type-Options": "nosniff",
        },
    )
