"""사진과 사진으로 만든 결과를 저장하고 읽는 곳. 암호화한 것만 밖(DB)에 남는다.

S3가 생기면(#34, #43) 여기서 바이트 대신 객체 키를 두면 된다.
"""

import os
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from uuid import UUID

from cryptography.fernet import Fernet
from PIL import Image, ImageOps
from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.orm import Session

from app.tryon.models import Clothing, Photo, TryonJob

LIFETIME = timedelta(days=30)  # 올린 날부터. 동의 문구의 기간과 같아야 한다
MAX_UPLOAD = 10 * 1024 * 1024
MAX_PIXELS = 40_000_000
MAX_SIDE = 2048


def _fernet() -> Fernet:
    """키가 없으면 평문으로 두지 않고 실패한다. PHOTO_KEY_FILE은 로컬용이다."""
    key = os.environ.get("PHOTO_KEY")
    if not key and (file := os.environ.get("PHOTO_KEY_FILE")):
        key = Path(file).read_text().strip()
    if not key:
        raise RuntimeError("PHOTO_KEY가 없어 사진을 저장하거나 읽을 수 없어요")
    return Fernet(key)


def seal(data: bytes) -> bytes:
    return _fernet().encrypt(data)


def unseal(data: bytes) -> bytes:
    return _fernet().decrypt(data)


def clean(raw: bytes) -> bytes:
    """진짜 사진인지 확인하고 픽셀만 남긴 JPEG로 다시 만든다. 위치 같은 부가 정보는
    새 그림으로 옮기지 않아 사라진다. 사진이 아니면 ValueError나 OSError."""
    try:
        with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > MAX_PIXELS:
                raise ValueError("too many pixels")
            upright = ImageOps.exif_transpose(image)
            upright.thumbnail((MAX_SIDE, MAX_SIDE))
            fresh = Image.new("RGB", upright.size)
            fresh.paste(upright.convert("RGB"))
    except (Image.DecompressionBombError, SyntaxError) as error:
        raise ValueError("broken image") from error
    out = BytesIO()
    fresh.save(out, "JPEG", quality=90)
    return out.getvalue()


def fresh(table: type[Photo] | type[Clothing]) -> ColumnElement[bool]:
    return table.created_at > func.now() - LIFETIME


def current_photo(session: Session, user_id: UUID) -> Photo | None:
    """기간이 지난 것은 아직 안 지워졌어도 없는 것으로 본다."""
    return session.scalar(select(Photo).where(Photo.user_id == user_id, fresh(Photo)))


def delete_photo(session: Session, user_id: UUID) -> None:
    """원본을 지우면 그 사진으로 만든 작업과 결과도 DB가 함께 지운다(외래 키).

    만들고 있던 작업은 줄이 없어져서 늦게 끝나도 결과를 남기지 못한다.
    """
    session.execute(delete(Photo).where(Photo.user_id == user_id))


def delete_clothes(session: Session, *where: ColumnElement[bool]) -> int:
    """내 옷을 지우면 그 옷을 입혀 만든 작업과 결과도 지운다. 지운 옷의 수를 돌려준다.

    옷을 먼저 지운다. 그 옷을 칸에 넣던 요청이 있으면 끝나기를 기다렸다가(router.py가
    옷을 잠근다) 그 작업까지 지운다.
    """
    gone = session.scalars(delete(Clothing).where(*where).returning(Clothing.id)).all()
    if gone:
        # ponytail: 작업 표를 다 훑는다. 느려지면 작업과 옷을 잇는 표를 둔다
        worn = func.jsonb_each_text(TryonJob.slots).table_valued("key", "value")
        session.execute(
            delete(TryonJob).where(
                select(worn.c.value)
                .where(worn.c.value.in_([str(i) for i in gone]))
                .exists()
            ),
            execution_options={"synchronize_session": False},
        )
    return len(gone)


def delete_expired(session: Session) -> int:
    rows = session.execute(delete(Photo).where(~fresh(Photo)).returning(Photo.id))
    return len(rows.all()) + delete_clothes(session, ~fresh(Clothing))
