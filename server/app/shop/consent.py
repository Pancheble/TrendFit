"""개인정보 수집 동의. 신체 정보와 사진을 저장하기 전에 확인한다."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.shop.models import Consent, ConsentKind

# 문구를 바꾸면 version도 바꾼다. 그러면 다시 동의를 받는다
CONSENTS = {
    ConsentKind.BODY: (
        "2026-12-24.3",
        (
            "키, 몸무게, 신발 사이즈와 어깨너비, 가슴·허리·엉덩이·허벅지둘레를 "
            "상품 실측과의 비교와 입어 보기에 쓰려고 저장해요. "
            "피부 타입은 화장품 순서를 정할 때만 쓰려고 저장해요. "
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
