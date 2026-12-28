from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class User(Base):
    """회원. 행동 기록과 취향은 `users.id`에 잇는다."""

    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(unique=True)  # 소문자로 저장한다
    password_hash: Mapped[str]  # Argon2id
    tryon_person: Mapped[str | None]  # 입어 보기에 쓸 모습(tryon.models.Person)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class LoginSession(Base):
    """로그인 상태. 쿠키의 토큰은 저장하지 않고 SHA-256만 둔다."""

    __tablename__ = "login_sessions"

    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LoginAttempt(Base):
    """이메일별 로그인 시도. 없는 계정도 똑같이 세어 계정이 있는지 드러나지 않게 한다."""

    __tablename__ = "login_attempts"

    email: Mapped[str] = mapped_column(primary_key=True)
    attempts: Mapped[int]
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SkinType(StrEnum):
    """직접 고른 피부 타입. 화장품 순서를 정할 때만 쓴다."""

    DRY = "dry"
    OILY = "oily"
    COMBINATION = "combination"
    SENSITIVE = "sensitive"


class BodyMeasurements(Base):
    """내 치수(cm)와 피부 타입. 개인 정보라 본인만 읽고 쓰고, 로그에 남기지 않는다.

    어깨너비만 너비이고 나머지는 둘레다. 모르는 부위는 null이다.
    """

    __tablename__ = "body_measurements"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    shoulder: Mapped[float | None]
    chest: Mapped[float | None]
    waist: Mapped[float | None]
    hip: Mapped[float | None]
    thigh: Mapped[float | None]
    # 입어 보기를 처음 열 때 동의를 받고 묻는다
    height_cm: Mapped[float | None]
    weight_kg: Mapped[float | None]
    shoe_mm: Mapped[int | None]
    skin_type: Mapped[SkinType | None] = mapped_column(String)


class WishlistItem(Base):
    """찜한 상품. 저장한 코디는 `outfit_saves`에 따로 둔다."""

    __tablename__ = "wishlist_items"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ConsentKind(StrEnum):
    BODY = "body"  # 신체 정보
    PHOTO = "photo"  # 사진


class Consent(Base):
    """언제 어떤 내용에 동의했는지. 문구가 바뀌어도 그때 본 글이 남는다."""

    __tablename__ = "consents"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[ConsentKind] = mapped_column(String)
    version: Mapped[str]
    text: Mapped[str]
    agreed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
