"""30일이 지난 내 사진과 내 옷, 그 결과를 지운다: `python -m app.tryon.cleanup`

compose.yaml이 1시간마다 부른다. 배포(#43)에서는 EventBridge 스케줄이 같은 명령을 부른다.
"""

import logging

from sqlalchemy.orm import Session

import app.outfit.models  # 외래 키가 가리키는 표
import app.shop.models  # noqa: F401
from app.db import get_engine
from app.tryon.storage import delete_expired

logger = logging.getLogger(__name__)


def run() -> int:
    with Session(get_engine()) as session:
        count = delete_expired(session)
        session.commit()
    logger.info("30일이 지난 사진 %d개를 지웠어요", count)
    return count


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run()
