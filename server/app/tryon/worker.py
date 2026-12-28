"""이미지 생성 워커. 서버와 따로 띄운다: `python -m app.tryon.worker`

큐는 tryon_jobs 표다. SQS로 옮길 때는 넣는 곳(router.enqueue)에서 작업 번호를 보내고,
여기서는 `next_job` 대신 받은 번호로 `process`를 부른다. `process`는 같은 번호가
여러 번 와도 한 번만 처리하므로 그대로 쓴다.
"""

import logging
import time
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

import app.outfit.models  # 외래 키가 가리키는 표
import app.shop.models  # noqa: F401
from app.db import get_engine
from app.tryon import editor, storage
from app.tryon.models import JobStatus, Tryon, TryonJob

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
LEASE = timedelta(minutes=5)  # 이만큼 소식이 없으면 워커가 죽은 것으로 본다
IDLE_SECONDS = 0.5

expired = and_(TryonJob.status == JobStatus.RUNNING, TryonJob.lease_until < func.now())


def next_job(session: Session) -> UUID | None:
    # 마지막 시도 중에 워커가 죽은 작업은 다시 하지 않는다
    session.execute(
        update(TryonJob)
        .where(expired, TryonJob.attempts >= MAX_ATTEMPTS)
        .values(status=JobStatus.FAILED)
    )
    session.commit()
    return session.scalar(
        select(TryonJob.id)
        .where(or_(TryonJob.status == JobStatus.QUEUED, expired))
        .order_by(TryonJob.created_at)
        .limit(1)
    )


def process(job_id: UUID) -> None:
    """작업 하나를 한 번 시도한다. 이미 끝났거나 누가 하고 있으면 아무것도 안 한다."""
    with Session(get_engine()) as session:
        claimed = session.execute(
            update(TryonJob)
            .where(
                TryonJob.id == job_id,
                TryonJob.attempts < MAX_ATTEMPTS,
                or_(TryonJob.status == JobStatus.QUEUED, expired),
            )
            .values(
                status=JobStatus.RUNNING,
                attempts=TryonJob.attempts + 1,
                lease_until=func.now() + LEASE,
            )
            .returning(
                TryonJob.attempts, TryonJob.slots, TryonJob.photo_id, TryonJob.face
            )
        ).one_or_none()
        session.commit()
    if claimed is None:
        return
    attempt, slots, photo_id, face = claimed
    # 이미지를 만드는 동안에는 DB 연결을 잡고 있지 않는다
    try:
        with Session(get_engine()) as session:
            look = editor.load_look(session, slots)
            look.model = editor.load_model(session, photo_id, face)
            look.photos = editor.load_photos(look)
        edited = editor.edit(look)
        # 사진으로 만든 결과에는 얼굴과 몸, 내 옷이 담긴다
        sealed = bool(photo_id or look.photos)
        image = storage.seal(edited.image) if sealed else edited.image
    except Exception:
        logger.exception("이미지 작업 실패: %s (%d번째)", job_id, attempt)
        # ponytail: 쉬지 않고 다시 한다. 외부 API를 붙이면(#51) 간격을 둔다
        retry = attempt < MAX_ATTEMPTS
        finish(job_id, attempt, status=JobStatus.QUEUED if retry else JobStatus.FAILED)
    else:
        finish(
            job_id,
            attempt,
            status=JobStatus.DONE,
            image=image,
            sealed=sealed,
            media_type=edited.media_type,
            sample=edited.sample,
        )


def finish(job_id: UUID, attempt: int, **values: Any) -> None:
    with Session(get_engine()) as session:
        job = session.execute(
            update(TryonJob)
            # 그 사이 다른 워커가 넘겨받았으면 늦은 결과는 버린다
            .where(
                TryonJob.id == job_id,
                TryonJob.status == JobStatus.RUNNING,
                TryonJob.attempts == attempt,
            )
            .values(**values)
            .returning(TryonJob.tryon_id, TryonJob.slot)
        ).one_or_none()
        if job and job.slot is None and values["status"] == JobStatus.DONE:
            # 처음 여는 이미지. 그 사이 바꾼 것을 남겼으면 덮지 않는다
            session.execute(
                update(Tryon)
                .where(Tryon.id == job.tryon_id, Tryon.image_job_id.is_(None))
                .values(image_job_id=job_id)
            )
        session.commit()


def run_once() -> bool:
    """기다리는 작업 하나를 시도한다. 할 일이 없으면 False."""
    with Session(get_engine()) as session:
        job_id = next_job(session)
    if job_id is None:
        return False
    process(job_id)
    return True


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    logger.info("이미지 워커 시작")
    while True:
        if not run_once():
            time.sleep(IDLE_SECONDS)
