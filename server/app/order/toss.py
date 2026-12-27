"""토스페이먼츠. 바깥과 말하는 곳은 이 파일의 `send` 하나이고, 시험은 그것만 바꾼다.

키는 환경 변수 TOSS_CLIENT_KEY, TOSS_SECRET_KEY로만 받는다. 데모라서 테스트 키(test_)만
쓴다. 실제 돈이 나가는 키를 넣으면 키가 없는 것으로 본다.
"""

import json
import os
from base64 import b64encode
from http.client import HTTPException
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

API = "https://api.tosspayments.com/v1/payments"
TIMEOUT = 10  # 초


class Unknown(Exception):
    """결과를 모른다. 됐을 수도 있으니 재고와 주문을 건드리지 않고 나중에 다시 묻는다."""


class Refused(Exception):
    """확실히 안 됐다."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(code)
        self.code, self.message = code, message


def _key(name: str) -> str | None:
    key = os.environ.get(name, "")
    return key if key.startswith("test_") else None


def client_key() -> str | None:
    """화면의 결제창에 넣는 키. 둘 다 있어야 결제할 수 있다."""
    return _key("TOSS_SECRET_KEY") and _key("TOSS_CLIENT_KEY")


def send(
    method: str, path: str, body: dict[str, Any] | None, idempotency_key: str | None
) -> tuple[int, dict[str, Any]]:
    secret = _key("TOSS_SECRET_KEY")
    if secret is None:
        raise Unknown("키가 없다")
    headers = {
        # 비밀번호가 없다는 뜻으로 키 뒤에 콜론을 붙인다
        "Authorization": "Basic " + b64encode(f"{secret}:".encode()).decode(),
        "Content-Type": "application/json",
    }
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    data = None if body is None else json.dumps(body).encode()
    request = Request(API + path, data, headers, method=method)
    try:
        with urlopen(request, timeout=TIMEOUT) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        with error:
            return error.code, json.load(error)


def _call(
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    try:
        status, data = send(method, path, body, idempotency_key)
    except (OSError, ValueError, HTTPException) as error:  # 시간 초과, 끊김, JSON 아님
        raise Unknown(type(error).__name__) from None
    if status == 200:
        return data
    code = str(data.get("code"))
    # 같은 멱등키의 앞 요청이 아직 처리 중이거나 저쪽 오류면 됐는지 알 수 없다
    if status >= 500 or status in (408, 429) or code == "IDEMPOTENT_REQUEST_PROCESSING":
        raise Unknown(code)
    raise Refused(code, str(data.get("message") or "결제하지 못했어요"))


def confirm(payment_key: str, order_id: str, amount: int) -> dict[str, Any]:
    """승인. 주문 번호를 멱등키로 써서 같은 주문은 한 번만 승인된다."""
    body = {"paymentKey": payment_key, "orderId": order_id, "amount": amount}
    return _call("POST", "/confirm", body, order_id)


def find(payment_key: str) -> dict[str, Any] | None:
    """조회. 그런 결제가 없으면 None."""
    try:
        return _call("GET", f"/{quote(payment_key, safe='')}")
    except Refused as error:
        if error.code == "NOT_FOUND_PAYMENT":
            return None
        # 키가 틀린 것처럼 묻지 못한 것이지 결제가 안 됐다는 뜻이 아니다
        raise Unknown(error.code) from None


def cancel(
    payment_key: str, reason: str, idempotency_key: str, amount: int | None = None
) -> None:
    """취소. amount가 없으면 전부 취소한다."""
    body: dict[str, Any] = {"cancelReason": reason}
    if amount is not None:
        body["cancelAmount"] = amount
    try:
        _call("POST", f"/{quote(payment_key, safe='')}/cancel", body, idempotency_key)
    except Refused as error:
        if error.code != "ALREADY_CANCELED_PAYMENT":
            raise
