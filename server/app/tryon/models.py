from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, LargeBinary, String, false, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class HairStyle(StrEnum):
    """입어 보기에서만 고르는 헤어. 파는 상품이 아니라서 상품 표에 넣지 않는다."""

    LONG_STRAIGHT = "long_straight"
    LONG_WAVE = "long_wave"
    MEDIUM = "medium"
    BOB = "bob"


class Person(StrEnum):
    """입어 보기에 쓰는 모습. 내 사진이거나 직접 그린 가상 얼굴(faces/)이다."""

    PHOTO = "photo"
    FACE_ROUND = "face_round"
    FACE_LONG = "face_long"
    FACE_SQUARE = "face_square"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELED = "canceled"  # 시작하기 전에 다른 것으로 바뀌었다


class Choice(StrEnum):
    """바꾼 결과를 보고 고른 것."""

    KEEP = "keep"
    ONLY_THIS_TIME = "only_this_time"
    AWKWARD = "awkward"


class Photo(Base):
    """내 사진 한 장. data는 암호화한 JPEG이고 storage.py로만 읽고 쓴다."""

    __tablename__ = "photos"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class Clothing(Base):
    """렌즈로 넣은 내 옷 한 벌. 가진 옷이지만 상품이 아니라서 상품 표에 넣지 않는다.

    사진의 암호화, 보관 기간, 삭제는 내 사진과 같은 함수(storage.py)로 한다.
    """

    __tablename__ = "clothes"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    slot: Mapped[str]  # 옷의 종류. 들어갈 칸과 같다
    color: Mapped[str | None]  # 모르면 null
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class Tryon(Base):
    """입어 보기 한 번. slots와 image_job_id가 "지금" 모습이다.

    바꾼 결과는 사용자가 남기겠다고 할 때까지 candidate_job_id로만 가리킨다.
    늦게 끝난 예전 작업은 아무도 가리키지 않으니 화면에 나올 수 없다.
    """

    __tablename__ = "tryons"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    outfit_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("outfits.id", ondelete="SET NULL")
    )
    # 칸 → 상품 ID, 내 옷 ID, 헤어 스타일. 비어 있는 칸은 넣지 않는다
    slots: Mapped[dict[str, str]] = mapped_column(JSONB)
    locked: Mapped[list[str]] = mapped_column(JSONB, default=list)  # 고정한 칸
    # 열 때 든 것. 고른 것을 빼면 여기로 돌아간다. 이것까지 뺀 칸은 지운다
    opened_with: Mapped[dict[str, str]] = mapped_column(
        JSONB, default=dict, server_default="{}"
    )
    # 두 표가 서로를 가리키게 되어 외래 키는 걸지 않는다
    image_job_id: Mapped[UUID | None]
    candidate_job_id: Mapped[UUID | None]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class TryonJob(Base):
    """이미지 작업 하나. id가 작업 번호이고, 칸 바꾸기면 행동 기록의 swap_id다."""

    __tablename__ = "tryon_jobs"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    tryon_id: Mapped[UUID] = mapped_column(ForeignKey("tryons.id", ondelete="CASCADE"))
    slot: Mapped[str | None]  # 바꾸는 칸. 처음 여는 이미지면 null
    slots: Mapped[dict[str, str]] = mapped_column(JSONB)  # 그릴 모습 전체
    status: Mapped[JobStatus] = mapped_column(
        String, default=JobStatus.QUEUED, index=True
    )
    attempts: Mapped[int] = mapped_column(default=0)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 사진으로 그리는 작업이면 photo_id가 있다. 원본을 지우면 이 줄도 함께 지워진다
    photo_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("photos.id", ondelete="CASCADE"), index=True
    )
    face: Mapped[Person | None] = mapped_column(String)  # 가상 얼굴
    # ponytail: 결과를 DB에 둔다. 비공개 S3가 생기면(#34) storage.py에서 키만 남긴다
    image: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    # 내 사진이나 내 옷으로 그려서 image를 암호화했다
    sealed: Mapped[bool] = mapped_column(default=False, server_default=false())
    media_type: Mapped[str | None]
    error: Mapped[str | None]  # 다시 해도 안 되는 이유. 화면에 그대로 보인다
    sample: Mapped[bool | None]  # 진짜 편집이 아니라 예시 그림이다
    choice: Mapped[Choice | None] = mapped_column(String)
    # 칸을 본 뒤 바꾸기까지. 고를 때 행동 기록에 옮긴다
    elapsed_ms: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class TryonResult(Base):
    """가상 모델에게 입힌 결과. 같은 조합이면 모델을 다시 부르지 않고 이것을 쓴다.

    내 사진이나 내 옷이 든 결과는 여기에 두지 않는다. 그것은 작업(TryonJob)에만
    암호화해 두고 원본과 함께 지운다. key를 만드는 법은 backend.py에 있다.
    """

    __tablename__ = "tryon_results"

    key: Mapped[str] = mapped_column(primary_key=True)
    # ponytail: 쌓이기만 한다. 커지면 오래 안 쓴 것부터 지운다
    image: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
