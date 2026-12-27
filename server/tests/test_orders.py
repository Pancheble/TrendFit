"""주문과 테스트 결제. 결제대행사만 가짜로 바꾼다."""

import json
import threading
from base64 import b64decode
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_cart import add, member
from test_products import product

from app.catalog.models import Product, ProductSize, Seller
from app.contract import ProductKind
from app.order import sweep, toss
from app.order.models import Order, Payment
from app.reco.models import Action

SHIRT = UUID("00000000-0000-4000-8000-00000000000a")
COAT = UUID("00000000-0000-4000-8000-00000000000b")
LIP = UUID("00000000-0000-4000-8000-00000000000c")


class FakeToss:
    """토스가 하는 일만 흉내 낸다: 승인은 한 번, 같은 멱등키면 같은 답."""

    def __init__(self) -> None:
        self.payments: dict[str, dict[str, Any]] = {}
        self.answers: dict[str, tuple[int, dict[str, Any]]] = {}
        self.approved: list[str] = []
        self.canceled: list[int] = []
        self.trouble: list[str] = []  # 다음 요청부터 차례로 겪을 일
        self.lock = threading.Lock()

    def pay(self, payment: dict[str, Any], **changes: Any) -> dict[str, Any]:
        """결제창에서 카드 인증을 마친다. 화면이 서버에 보낼 값을 돌려준다."""
        key = f"key-{uuid4()}"
        self.payments[key] = {
            "orderId": payment["id"],
            "totalAmount": payment["amount"],
            "status": "IN_PROGRESS",
        } | changes
        return {"payment_key": key, "amount": payment["amount"]}

    def send(
        self, method: str, path: str, body: Any, idempotency_key: str | None
    ) -> tuple[int, dict[str, Any]]:
        with self.lock:
            trouble = self.trouble.pop(0) if self.trouble else ""
            if trouble == "lost request":
                raise TimeoutError
            if trouble == "down":
                return 500, {"code": "FAILED_INTERNAL_SYSTEM_PROCESSING"}
            if trouble == "refuse":
                return 400, {"code": "REJECT_CARD_COMPANY", "message": "한도 초과예요"}
            if idempotency_key not in self.answers or method == "GET":
                answer = self._do(method, path, body)
                if idempotency_key:
                    self.answers[idempotency_key] = answer
            else:
                answer = self.answers[idempotency_key]
            if trouble == "lost answer":
                raise TimeoutError
            return answer

    def _do(self, method: str, path: str, body: Any) -> tuple[int, dict[str, Any]]:
        key = body["paymentKey"] if path == "/confirm" else path.split("/")[1]
        payment = self.payments.get(key)
        if payment is None:
            return 404, {"code": "NOT_FOUND_PAYMENT", "message": "없는 결제"}
        if path == "/confirm":
            if payment["status"] == "DONE":
                return 400, {"code": "ALREADY_PROCESSED_PAYMENT", "message": "처리됨"}
            if payment["status"] == "EXPIRED":
                return 404, {"code": "NOT_FOUND_PAYMENT_SESSION", "message": "만료"}
            if payment["status"] == "IN_PROGRESS":
                payment["status"] = "DONE"
                self.approved.append(key)
        elif path.endswith("/cancel"):
            self.canceled.append(body.get("cancelAmount", payment["totalAmount"]))
        return 200, dict(payment)


@pytest.fixture
def bank(monkeypatch: pytest.MonkeyPatch) -> FakeToss:
    fake = FakeToss()
    monkeypatch.setattr(toss, "send", fake.send)
    monkeypatch.setenv("TOSS_CLIENT_KEY", "test_client")
    monkeypatch.setenv("TOSS_SECRET_KEY", "test_secret")
    return fake


@pytest.fixture
def shop(session: Session) -> Session:
    """판매자 둘의 상품 셋. 코트는 하나 남았다."""
    clothes, beauty = Seller(name="연습옷장"), Seller(name="모의화장대")
    session.add_all([clothes, beauty])
    session.flush()
    for product_id, name, price, seller, stock in (
        (SHIRT, "셔츠", 30_000, clothes, 5),
        (COAT, "코트", 100_000, clothes, 1),
        (LIP, "립", 10_000, beauty, 9),
    ):
        session.add(
            product(
                id=product_id,
                kind=ProductKind.VIRTUAL_SELLER,
                name=name,
                price=price,
                seller_id=seller.id,
                sizes=[ProductSize(size="M", position=0, stock=stock)],
            )
        )
    session.commit()
    return session


def stock(session: Session, product_id: UUID) -> int:
    session.rollback()
    return session.scalars(
        select(ProductSize.stock).where(ProductSize.product_id == product_id)
    ).one()


def start(me: TestClient, amount: int | None = None) -> Any:
    if amount is None:
        amount = me.get("/api/me/cart").json()["total"]
    return me.post("/api/me/payments", json={"amount": amount})


def confirm(me: TestClient, payment: dict[str, Any], sent: dict[str, Any]) -> Any:
    return me.post(f"/api/me/payments/{payment['id']}/confirm", json=sent)


def later(session: Session) -> None:
    """시간이 한참 지난 것으로 하고 정리 작업을 돌린다."""
    past = datetime.now(UTC) - timedelta(hours=1)
    session.execute(update(Payment).values(expires_at=past, asked_at=past))
    session.execute(update(Order).values(asked_at=past))
    session.commit()
    sweep.run()


def bought(session: Session, bank: FakeToss, me: TestClient) -> dict[str, Any]:
    """셔츠 두 장과 립 하나를 산다."""
    add(me, SHIRT, quantity=2)
    add(me, LIP)
    payment = start(me).json()
    paid = confirm(me, payment, bank.pay(payment))
    assert paid.status_code == 200, paid.text
    data: dict[str, Any] = paid.json()
    return data


def owned(me: TestClient) -> list[str]:
    return [item["name"] for item in me.get("/api/me/owned").json()]


def test_결제가_끝나면_주문이_판매자별로_나뉜다(shop: Session, bank: FakeToss) -> None:
    me = member("a@example.com")
    add(me, COAT)
    me.patch(f"/api/me/cart/{COAT}?size=M", json={"selected": False})

    paid = bought(shop, bank, me)

    assert (paid["status"], paid["amount"], paid["name"]) == (
        "paid",
        70_000,
        "셔츠 외 1건",
    )
    assert [
        (o["seller_name"], o["total"], [(x["name"], x["quantity"]) for x in o["lines"]])
        for o in paid["orders"]
    ] == [
        ("모의화장대", 10_000, [("립", 1)]),
        ("연습옷장", 60_000, [("셔츠", 2)]),
    ]
    assert me.get("/api/me/orders").json() == paid["orders"]
    assert (stock(shop, SHIRT), stock(shop, LIP), stock(shop, COAT)) == (3, 8, 1)
    # 산 것만 장바구니에서 빠진다
    [group] = me.get("/api/me/cart").json()["groups"]
    assert [line["name"] for line in group["items"]] == ["코트"]
    # 가장 강한 취향 신호로 남는다
    kinds = shop.scalars(select(Action.product_id).where(Action.kind == "purchase"))
    assert set(kinds) == {SHIRT, LIP}


def test_하나_남은_상품을_동시에_주문하면_한_명만_성공한다(
    shop: Session, bank: FakeToss
) -> None:
    people = [member(f"{i}@example.com") for i in range(8)]
    for person in people:
        assert add(person, COAT).status_code == 200
    gate = threading.Barrier(len(people))

    def order(person: TestClient) -> int:
        gate.wait()
        return int(start(person, 100_000).status_code)

    with ThreadPoolExecutor(len(people)) as pool:
        codes = sorted(pool.map(order, people))

    assert codes == [201] + [409] * 7
    assert stock(shop, COAT) == 0


def test_여러_상품_중_하나라도_모자라면_아무것도_잡지_않는다(
    shop: Session, bank: FakeToss
) -> None:
    me, other = member("a@example.com"), member("b@example.com")
    for product_id in (SHIRT, COAT, LIP):
        add(me, product_id)
    add(other, COAT)
    assert start(other).status_code == 201

    refused = start(me, 140_000)

    assert refused.status_code == 409
    assert (stock(shop, SHIRT), stock(shop, LIP)) == (5, 9)


def test_같은_결제_요청이_두_번_와도_승인과_주문은_하나다(
    shop: Session, bank: FakeToss
) -> None:
    me = member("a@example.com")
    add(me, SHIRT)
    payment = start(me).json()
    sent = bank.pay(payment)
    gate = threading.Barrier(5)

    def again(_: int) -> int:
        gate.wait()
        return int(confirm(me, payment, sent).status_code)

    with ThreadPoolExecutor(5) as pool:
        assert set(pool.map(again, range(5))) == {200}

    last = confirm(me, payment, sent).json()
    assert last["status"] == "paid"
    assert len(bank.approved) == 1
    assert me.get("/api/me/orders").json() == last["orders"]
    assert len(last["orders"]) == 1
    assert stock(shop, SHIRT) == 4


def test_버튼을_두_번_눌러도_재고는_한_번만_잡는다(
    shop: Session, bank: FakeToss
) -> None:
    me = member("a@example.com")
    add(me, SHIRT)
    gate = threading.Barrier(4)

    def press(_: int) -> int:
        gate.wait()
        return int(start(me, 30_000).status_code)

    with ThreadPoolExecutor(4) as pool:
        codes = set(pool.map(press, range(4)))

    assert 201 in codes
    assert codes <= {201, 409}
    assert stock(shop, SHIRT) == 4


def test_결제가_실패하면_재고가_돌아온다(shop: Session, bank: FakeToss) -> None:
    me = member("a@example.com")
    add(me, COAT)
    payment = start(me).json()
    assert stock(shop, COAT) == 0
    sent = bank.pay(payment)
    bank.trouble = ["refuse"]

    refused = confirm(me, payment, sent)

    assert (refused.status_code, refused.json()["detail"]) == (409, "한도 초과예요")
    assert stock(shop, COAT) == 1
    # 실패한 결제를 다시 보내도 되살아나지 않고, 장바구니는 그대로다
    assert confirm(me, payment, sent).status_code == 409
    assert (bank.approved, stock(shop, COAT)) == ([], 1)
    assert me.get("/api/me/cart").json()["total"] == 100_000


def test_시간이_지나면_재고가_돌아오고_승인하지_않는다(
    shop: Session, bank: FakeToss
) -> None:
    me = member("a@example.com")
    add(me, COAT)
    payment = start(me).json()

    later(shop)

    assert stock(shop, COAT) == 1
    refused = confirm(me, payment, bank.pay(payment))
    assert refused.status_code == 409
    assert "시간이 지나" in refused.json()["detail"]
    assert (bank.approved, stock(shop, COAT)) == ([], 1)


def test_정리_작업이_돌기_전이라도_늦은_결제는_승인하지_않는다(
    shop: Session, bank: FakeToss
) -> None:
    me = member("a@example.com")
    add(me, COAT)
    payment = start(me).json()
    shop.execute(update(Payment).values(expires_at=datetime.now(UTC)))
    shop.commit()

    assert confirm(me, payment, bank.pay(payment)).status_code == 409
    assert (bank.approved, stock(shop, COAT)) == ([], 1)


def test_결제를_그만두면_재고가_바로_돌아온다(shop: Session, bank: FakeToss) -> None:
    me, other = member("a@example.com"), member("b@example.com")
    add(me, COAT)
    payment = start(me).json()
    url = f"/api/me/payments/{payment['id']}/release"

    assert other.post(url).status_code == 204  # 남의 결제는 그대로다
    assert stock(shop, COAT) == 0
    assert me.post(url).status_code == 204
    assert me.post(url).status_code == 204  # 두 번 돌려놓지 않는다
    assert stock(shop, COAT) == 1


def test_끝난_결제는_그만둘_수_없다(shop: Session, bank: FakeToss) -> None:
    me = member("a@example.com")
    paid = bought(shop, bank, me)

    me.post(f"/api/me/payments/{paid['id']}/release")

    assert stock(shop, SHIRT) == 3
    assert len(me.get("/api/me/orders").json()) == 2


def test_결제창을_닫고_다시_주문하면_앞에서_잡은_재고를_쓴다(
    shop: Session, bank: FakeToss
) -> None:
    me = member("a@example.com")
    add(me, COAT)
    first = start(me).json()

    second = start(me, 100_000)

    assert second.status_code == 201
    assert stock(shop, COAT) == 0
    assert confirm(me, first, bank.pay(first)).status_code == 409
    assert confirm(me, second.json(), bank.pay(second.json())).status_code == 200


def test_화면의_금액이_서버의_계산과_다르면_거절한다(
    shop: Session, bank: FakeToss
) -> None:
    me = member("a@example.com")
    add(me, SHIRT)

    assert start(me, 1).status_code == 409
    shop.get_one(Product, SHIRT).price = 35_000
    shop.commit()
    assert start(me, 30_000).status_code == 409
    assert stock(shop, SHIRT) == 5

    payment = start(me, 35_000).json()
    sent = bank.pay(payment) | {"amount": 100}  # 결제창으로 간 금액을 바꿨다
    assert confirm(me, payment, sent).status_code == 409
    assert (bank.approved, stock(shop, SHIRT)) == ([], 5)


def test_다른_주문에_쓴_결제_번호는_받지_않는다(shop: Session, bank: FakeToss) -> None:
    me, other = member("a@example.com"), member("b@example.com")
    add(me, SHIRT)
    payment = start(me).json()
    sent = bank.pay(payment)
    confirm(me, payment, sent)
    add(other, SHIRT)
    mine = start(other).json()

    # 우리 DB에 있는 번호
    assert confirm(other, mine, sent).status_code == 409
    # 우리 DB에는 없지만 토스에서 다른 주문으로 끝난 번호
    stolen = bank.pay({"id": str(uuid4()), "amount": 30_000}, status="DONE")
    assert confirm(other, mine, stolen).status_code == 409

    assert other.get("/api/me/orders").json() == []
    assert stock(shop, SHIRT) == 4


@pytest.mark.parametrize("trouble", ["lost request", "lost answer", "down"])
def test_승인_결과를_모르면_재고를_잡아_두고_나중에_마무리한다(
    shop: Session, bank: FakeToss, trouble: str
) -> None:
    me = member("a@example.com")
    add(me, COAT)
    payment = start(me).json()
    sent = bank.pay(payment)
    bank.trouble = [trouble]

    waiting = confirm(me, payment, sent)

    assert (waiting.status_code, waiting.json()["status"]) == (200, "confirming")
    assert stock(shop, COAT) == 0
    # 결과를 모르는 동안에는 같은 장바구니로 또 결제할 수 없다
    assert start(me, 100_000).status_code == 409
    later(shop)
    assert confirm(me, payment, sent).json()["status"] == "paid"
    assert (len(bank.approved), stock(shop, COAT)) == (1, 0)
    assert len(me.get("/api/me/orders").json()) == 1


def test_승인_결과를_모르다가_만료됐으면_재고가_돌아온다(
    shop: Session, bank: FakeToss
) -> None:
    me = member("a@example.com")
    add(me, COAT)
    payment = start(me).json()
    sent = bank.pay(payment)
    bank.trouble = ["lost request"]
    confirm(me, payment, sent)
    bank.payments[sent["payment_key"]]["status"] = "EXPIRED"

    later(shop)

    assert stock(shop, COAT) == 1
    assert confirm(me, payment, sent).status_code == 409


def test_화면이_다시_물으면_정리_작업을_기다리지_않는다(
    shop: Session, bank: FakeToss
) -> None:
    me = member("a@example.com")
    add(me, COAT)
    payment = start(me).json()
    sent = bank.pay(payment)
    bank.trouble = ["lost answer"]
    confirm(me, payment, sent)
    past = datetime.now(UTC) - timedelta(minutes=1)
    shop.execute(update(Payment).values(asked_at=past))
    shop.commit()

    assert confirm(me, payment, sent).json()["status"] == "paid"


def test_바로_결제되지_않는_수단은_받지_않는다(shop: Session, bank: FakeToss) -> None:
    me = member("a@example.com")
    add(me, COAT)
    payment = start(me).json()

    refused = confirm(me, payment, bank.pay(payment, status="WAITING_FOR_DEPOSIT"))

    assert refused.status_code == 409
    assert (bank.canceled, stock(shop, COAT)) == ([100_000], 1)


def test_주문을_취소하면_그_판매자의_결제와_재고만_돌아온다(
    shop: Session, bank: FakeToss
) -> None:
    me = member("a@example.com")
    lip, shirt = bought(shop, bank, me)["orders"]
    assert owned(me) == ["립", "셔츠"]

    canceled = me.post(f"/api/me/orders/{shirt['id']}/cancel")
    again = me.post(f"/api/me/orders/{shirt['id']}/cancel")

    assert (canceled.status_code, canceled.json()["status"]) == (200, "canceled")
    assert again.json() == canceled.json()  # 두 번 눌러도 한 번만 돌려준다
    assert bank.canceled == [60_000]
    assert (stock(shop, SHIRT), stock(shop, LIP)) == (5, 8)
    assert owned(me) == ["립"]
    assert {o["id"]: o["status"] for o in me.get("/api/me/orders").json()} == {
        lip["id"]: "paid",
        shirt["id"]: "canceled",
    }
    undone = shop.scalars(
        select(Action.product_id).where(Action.kind == "purchase_cancel")
    ).all()
    assert undone == [SHIRT]


def test_같은_상품을_두_번_샀으면_하나를_취소해도_가진_옷에_남는다(
    shop: Session, bank: FakeToss
) -> None:
    me = member("a@example.com")
    first = bought(shop, bank, me)["orders"][1]
    bought(shop, bank, me)
    assert owned(me) == ["립", "셔츠"]

    me.post(f"/api/me/orders/{first['id']}/cancel")

    assert owned(me) == ["립", "셔츠"]


@pytest.mark.parametrize("trouble", ["lost request", "lost answer", "down"])
def test_취소_결과를_모르면_나중에_마무리한다(
    shop: Session, bank: FakeToss, trouble: str
) -> None:
    me = member("a@example.com")
    order = bought(shop, bank, me)["orders"][1]
    bank.trouble = [trouble]

    waiting = me.post(f"/api/me/orders/{order['id']}/cancel").json()

    assert waiting["status"] == "canceling"
    assert stock(shop, SHIRT) == 3
    later(shop)
    assert me.get("/api/me/orders").json()[1]["status"] == "canceled"
    assert (bank.canceled, stock(shop, SHIRT)) == ([60_000], 5)


def test_취소를_거절당하면_주문이_그대로고_다시_취소할_수_있다(
    shop: Session, bank: FakeToss
) -> None:
    me = member("a@example.com")
    order = bought(shop, bank, me)["orders"][1]
    bank.trouble = ["refuse"]
    url = f"/api/me/orders/{order['id']}/cancel"

    assert me.post(url).status_code == 409
    assert me.get("/api/me/orders").json()[1]["status"] == "paid"
    assert (stock(shop, SHIRT), owned(me)) == (3, ["립", "셔츠"])
    assert me.post(url).json()["status"] == "canceled"


def test_주문할_때의_이름과_가격이_남는다(shop: Session, bank: FakeToss) -> None:
    me = member("a@example.com")
    bought(shop, bank, me)
    shirt = shop.get_one(Product, SHIRT)
    shirt.name, shirt.price = "바뀐 이름", 1_000
    shop.commit()

    line = me.get("/api/me/orders").json()[1]["lines"][0]

    assert (line["name"], line["price"]) == ("셔츠", 30_000)


def test_남의_결제와_주문은_보거나_바꿀_수_없다(
    shop: Session, bank: FakeToss, client: TestClient
) -> None:
    me, other = member("a@example.com"), member("b@example.com")
    paid = bought(shop, bank, me)
    order = paid["orders"][0]["id"]

    assert other.get("/api/me/orders").json() == []
    assert other.get("/api/me/owned").json() == []
    assert other.post(f"/api/me/orders/{order}/cancel").status_code == 404
    assert confirm(other, paid, bank.pay(paid)).status_code == 404
    assert bank.canceled == []
    for method, url in (
        ("GET", "/api/me/orders"),
        ("GET", "/api/me/owned"),
        ("POST", f"/api/me/orders/{order}/cancel"),
    ):
        assert client.request(method, url).status_code == 401
    assert start(client, 1).status_code == 401


def test_가상_입점사_상품만_결제한다(shop: Session, bank: FakeToss) -> None:
    me = member("a@example.com")
    shop.get_one(Product, SHIRT).kind = ProductKind.REAL
    shop.commit()
    add(me, SHIRT)

    assert start(me).status_code == 409
    assert stock(shop, SHIRT) == 5


def test_빈_장바구니는_주문할_수_없다(shop: Session, bank: FakeToss) -> None:
    assert start(member("a@example.com"), 0).status_code == 409


@pytest.mark.parametrize("secret", ["", "live_secret"])
def test_테스트_키가_아니면_결제하지_않는다(
    shop: Session, bank: FakeToss, monkeypatch: pytest.MonkeyPatch, secret: str
) -> None:
    monkeypatch.setenv("TOSS_SECRET_KEY", secret)
    me = member("a@example.com")
    add(me, SHIRT)

    assert me.get("/api/payments/config").json() == {"client_key": None}
    assert start(me).status_code == 503
    assert stock(shop, SHIRT) == 5


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[Any]]:
    """받은 요청을 적고, 멱등키에 적힌 상태로 답하는 진짜 HTTP 서버."""
    seen: list[Any] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            seen.append((self.path, dict(self.headers), json.loads(body)))
            self.send_response(int(body and json.loads(body)["amount"]))
            self.end_headers()
            self.wfile.write(b'{"code": "SOME", "message": "msg"}')

        def log_message(self, *args: Any) -> None:
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as http:
        threading.Thread(target=http.serve_forever, daemon=True).start()
        monkeypatch.setattr(toss, "API", f"http://127.0.0.1:{http.server_port}")
        monkeypatch.setenv("TOSS_SECRET_KEY", "test_secret")
        yield seen
        http.shutdown()


def test_토스에_키와_멱등키를_보내고_답을_나눈다(server: list[Any]) -> None:
    assert toss.confirm("key", "order", 200)["code"] == "SOME"
    path, headers, body = server[0]
    assert path == "/confirm"
    assert body == {"paymentKey": "key", "orderId": "order", "amount": 200}
    assert headers["Idempotency-Key"] == "order"
    assert b64decode(headers["Authorization"].split()[1]) == b"test_secret:"

    with pytest.raises(toss.Refused, match="SOME"):
        toss.confirm("key", "order", 400)
    for status in (429, 500, 503):
        with pytest.raises(toss.Unknown):
            toss.confirm("key", "order", status)


def test_토스에_닿지_못하면_모르는_것으로_본다(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TOSS_SECRET_KEY", "test_secret")
    monkeypatch.setattr(toss, "API", "http://127.0.0.1:1")
    with pytest.raises(toss.Unknown):
        toss.confirm("key", "order", 1)


def test_가격_없는_상품은_결제할_수_없다(shop: Session, bank: FakeToss) -> None:
    me = member("a@example.com")
    add(me, COAT)
    # 가상 입점사 상품은 가격을 비울 수 없어 실제 상품으로 바꾼다
    coat = shop.get_one(Product, COAT)
    coat.kind, coat.price = ProductKind.REAL, None
    shop.commit()

    assert start(me, amount=0).status_code == 409
    assert start(me, amount=100_000).status_code == 409
    assert stock(shop, COAT) == 1

    add(me, SHIRT)  # 함께 담은 다른 상품은 살 수 있다
    payment = start(me).json()
    assert payment["amount"] == 30_000
