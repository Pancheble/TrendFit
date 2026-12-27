"""끝나지 않은 결제를 정리한다: `python -m app.order.sweep`

compose.yaml이 1분마다 부른다. 배포(#43)에서는 EventBridge 스케줄이 같은 명령을 부른다.
"""

import logging

from sqlalchemy.orm import Session

from app.db import get_engine
from app.order.payment import sweep

logger = logging.getLogger(__name__)


def run() -> int:
    with Session(get_engine()) as session:
        count = sweep(session)
    if count:
        logger.info("끝나지 않은 결제와 취소 %d개를 정리했어요", count)
    return count


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run()
