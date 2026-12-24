"""랭킹 배치. 행동을 쌓고, 배치를 돌리고, API로 순서를 본다."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_products import product

from app.contract import Attributes, Category, ProductKind
from app.reco.log import record, record_purchase
from app.reco.models import ActionKind
from app.reco.ranking import rebuild
from app.shop.models import User

A, B, C = (UUID(int=n) for n in (1, 2, 3))


@pytest.fixture(autouse=True)
def catalog(session: Session) -> None:
    """뒤로 갈수록 새 상품이라 기록이 없으면 C, B, A 순이다."""
    for day, (product_id, name, category) in enumerate(
        [(A, "A", "top"), (B, "B", "top"), (C, "C", "outer")], start=1
    ):
        session.add(
            product(
                id=product_id,
                name=name,
                attributes=Attributes(category=Category(category)),
                created_at=datetime(2026, 12, day, tzinfo=UTC),
            )
        )
    session.commit()


def people(session: Session, count: int) -> list[UUID]:
    users = [
        User(email=f"{uuid4()}@example.com", password_hash="-") for _ in range(count)
    ]
    session.add_all(users)
    session.commit()
    return [user.id for user in users]


def act(session: Session, user: UUID, kind: ActionKind, product_id: UUID) -> None:
    detail: dict[str, Any] = (
        {"size": "M", "quantity": 1} if kind.startswith("cart") else {}
    )
    record(session, user, kind, product_id, **detail)


def run(session: Session, client: TestClient, **params: Any) -> list[str]:
    rebuild(session)
    body = client.get("/api/products", params={"ranked": True, **params}).json()
    return [item["name"] for item in body["items"]]


def popular(client: TestClient) -> list[str]:
    return [item["name"] for item in client.get("/api/products").json()["items"]]


def test_배치_전에는_순위가_없고_인기순은_최신순이다(client: TestClient) -> None:
    body = client.get("/api/products", params={"ranked": True}).json()

    assert (body["items"], body["ranked_at"]) == ([], None)
    assert popular(client) == ["C", "B", "A"]


def test_기록이_없어도_갱신_시각은_남는다(session: Session, client: TestClient) -> None:
    assert run(session, client) == []
    first = client.get("/api/products").json()["ranked_at"]
    assert first is not None

    rebuild(session)

    assert client.get("/api/products").json()["ranked_at"] > first


def test_인기순과_랭킹이_같고_점수가_없으면_뒤에_최신순이다(
    session: Session, client: TestClient
) -> None:
    one, two = people(session, 2)
    act(session, one, ActionKind.VIEW, A)
    act(session, two, ActionKind.VIEW, A)
    act(session, one, ActionKind.VIEW, B)

    assert run(session, client) == ["A", "B"]
    assert popular(client) == ["A", "B", "C"]
    assert run(session, client, category="top") == ["A", "B"]
    assert run(session, client, category="outer") == []


def test_한_번_보이고_한_번_팔린_상품이_튀지_않는다(
    session: Session, client: TestClient
) -> None:
    buyer, *viewers = people(session, 6)
    for viewer in viewers:
        act(session, viewer, ActionKind.VIEW, A)
    act(session, buyer, ActionKind.VIEW, B)
    record_purchase(session, buyer, uuid4(), [(B, "M", 1)])

    assert run(session, client) == ["A", "B"]


def test_한_사람이_여러_번_눌러도_한_번이다(
    session: Session, client: TestClient
) -> None:
    fan, *others = people(session, 5)
    for _ in range(20):
        act(session, fan, ActionKind.VIEW, B)
        act(session, fan, ActionKind.WISH, B)
        act(session, fan, ActionKind.CART_ADD, B)
        act(session, fan, ActionKind.CART_REMOVE, B)
        act(session, fan, ActionKind.CART_ADD, B)
    for other in others:
        act(session, other, ActionKind.VIEW, A)

    assert run(session, client) == ["A", "B"]


@pytest.mark.parametrize(
    ("on", "off"),
    [
        (ActionKind.WISH, ActionKind.UNWISH),
        (ActionKind.CART_ADD, ActionKind.CART_REMOVE),
        (ActionKind.PURCHASE, ActionKind.PURCHASE_CANCEL),
    ],
    ids=["찜", "장바구니", "구매"],
)
def test_취소한_것은_세지_않는다(
    session: Session, client: TestClient, on: ActionKind, off: ActionKind
) -> None:
    one, two = people(session, 2)
    act(session, one, ActionKind.VIEW, A)
    act(session, two, on, B)
    assert run(session, client) == ["B", "A"]

    act(session, two, off, B)

    assert run(session, client) == ["A"]


def test_합성_상품은_순위에_없다(session: Session, client: TestClient) -> None:
    session.add(product(id=UUID(int=9), kind=ProductKind.SYNTHETIC))
    (one,) = people(session, 1)
    act(session, one, ActionKind.VIEW, UUID(int=9))
    session.commit()

    assert rebuild(session) == 0
