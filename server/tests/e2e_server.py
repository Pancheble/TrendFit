"""브라우저 시험(web/e2e)이 띄우는 서버. 결제대행사만 가짜로 바꾼다.

가짜 결제를 켜는 곳은 이 파일뿐이다. 평소 실행과 배포는 app.main:app을 띄우므로
tests/의 이 모듈을 직접 띄우지 않으면 켜지지 않는다. 금액 확인 같은 서버의 검사는
그대로 돈다.
"""

import os
from typing import Any

from app.main import app
from app.order import toss

__all__ = ["app"]


def send(
    method: str, path: str, body: dict[str, Any] | None, idempotency_key: str | None
) -> tuple[int, dict[str, Any]]:
    """승인만 흉내 낸다. 다른 요청이 오면 흐름이 달라진 것이니 실패한다."""
    assert (method, path) == ("POST", "/confirm") and body is not None
    return 200, {
        "orderId": body["orderId"],
        "totalAmount": body["amount"],
        "status": "DONE",
    }


toss.send = send
os.environ["TOSS_CLIENT_KEY"] = "test_e2e_client"
os.environ["TOSS_SECRET_KEY"] = "test_e2e_secret"
