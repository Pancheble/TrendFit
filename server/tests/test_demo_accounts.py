"""시연용 A·B 상태. 홈은 진짜 배치가 만든 것을 API로 읽는다."""

import secrets
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_orders import FakeToss

from app.catalog.models import Product, ProductSize
from app.catalog.virtual import lab
from app.contract import Attributes, Category, ColorName, Gender, ProductKind
from app.demo_accounts import EMAILS, create, reset
from app.main import app
from app.order import toss
from app.order.models import CartItem, Order, Payment
from app.order.payment import reserve
from app.order.router import put_in_cart, read_cart
from app.outfit.models import Outfit, OutfitItem
from app.reco.models import Action
from app.seed import seed
from app.shop.models import User, WishlistItem

PASSWORD = secrets.token_urlsafe(12)


def signed_in(email: str) -> TestClient:
    browser = TestClient(app, base_url="https://testserver")
    sent = {"email": email, "password": PASSWORD}
    assert browser.post("/api/login", json=sent).status_code == 200
    return browser


def homes() -> dict[str, dict[str, Any]]:
    found = {}
    for name, email in EMAILS.items():
        home = signed_in(email).get("/api/home").json()
        found[name] = {
            "popular": [p["id"] for p in home["popular"]["items"]],
            **{
                t["tab"]: [
                    (i["product"]["name"], [r["kind"] for r in i["reasons"]])
                    for i in t["items"]
                ]
                for t in home["tabs"]
            },
        }
    return found


def test_새_DB에서_만들면_A와_B의_홈이_다르다(session: Session) -> None:
    create(session, {"A": PASSWORD, "B": PASSWORD})

    found = homes()

    assert len(found["A"]["popular"]) == 7
    assert found["A"]["popular"] == found["B"]["popular"]
    assert found["A"]["clothes"] != found["B"]["clothes"]
    assert found["A"]["makeup"] != found["B"]["makeup"]
    # A는 저장한 재킷에 맞춘 옷이 앞에, B는 고른 립이 근거가 된 립이 앞에 온다
    assert found["A"]["clothes"][0][1][0] == "jacket"
    assert "swap" in found["B"]["makeup"][0][1]
    assert not any("jacket" in kinds for _, kinds in found["B"]["clothes"])


def test_시연_계정은_만들거나_되돌리면_바로_입어_볼_수_있다(session: Session) -> None:
    create(session, {"A": PASSWORD, "B": PASSWORD})

    def check_setup(email: str) -> None:
        response = signed_in(email).get("/api/me/tryon-setup")
        assert response.status_code == 200
        result = response.json()
        assert result["body"] == {"height_cm": 170, "weight_kg": 60, "shoe_mm": 250}
        assert result["person"] == "face_round"
        assert result["photo_expires_at"] is None
        assert {c["kind"]: c["agreed"] for c in result["consents"]} == {
            "body": True,
            "photo": False,
        }

    for email in EMAILS.values():
        check_setup(email)
        assert signed_in(email).delete("/api/me/measurements").status_code == 204

    reset(session)

    for email in EMAILS.values():
        check_setup(email)


def hold(session: Session, email: str) -> None:
    """재고를 잡은 결제까지 만든다. 결제대행사는 부르지 않는다."""
    user_id = session.scalars(select(User.id).where(User.email == email)).one()
    size = session.scalars(
        select(ProductSize)
        .where(ProductSize.stock > 0)
        .order_by(ProductSize.product_id, ProductSize.size)
    ).first()
    assert size is not None
    put_in_cart(session, user_id, size.product_id, size.size, 1)
    reserve(session, user_id, read_cart(session, user_id).total)


def pay_and_cancel_one(session: Session, toss: FakeToss) -> None:
    """B가 판매자 두 곳의 상품을 결제하고 한 곳의 주문을 취소한다."""
    browser = signed_in(EMAILS["B"])
    sizes = {
        seller: (product_id, size)
        for seller, product_id, size in session.execute(
            select(Product.seller_id, Product.id, ProductSize.size)
            .join(ProductSize)
            .where(ProductSize.stock > 0)
        )
    }
    for product_id, size in list(sizes.values())[:2]:
        line = {"product_id": str(product_id), "size": size, "quantity": 1}
        assert browser.post("/api/me/cart", json=line).status_code == 200
    total = browser.get("/api/me/cart").json()["total"]
    payment = browser.post("/api/me/payments", json={"amount": total}).json()
    url = f"/api/me/payments/{payment['id']}/confirm"
    orders = browser.post(url, json=toss.pay(payment)).json()["orders"]
    assert len(orders) == 2
    canceled = browser.post(f"/api/me/orders/{orders[0]['id']}/cancel")
    assert canceled.json()["status"] == "canceled"


def stocks(session: Session) -> int:
    return session.scalars(select(func.sum(ProductSize.stock))).one()


def counts(session: Session) -> list[int]:
    return [
        session.scalars(select(func.count()).select_from(table)).one()
        for table in (User, Action, WishlistItem, CartItem, Payment, Order)
    ]


def test_되돌리면_A와_B의_것만_지우고_재고가_돌아온다(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeToss()
    monkeypatch.setattr(toss, "send", fake.send)
    monkeypatch.setenv("TOSS_CLIENT_KEY", "test_ck_demo")
    monkeypatch.setenv("TOSS_SECRET_KEY", "test_sk_demo")
    # 다른 회원의 행동과 잡아 둔 재고는 되돌려도 남는다
    seed(session)
    other = TestClient(app, base_url="https://testserver")
    sent = {"email": "other@example.com", "password": PASSWORD}
    assert other.post("/api/signup", json=sent).status_code == 201
    hold(session, "other@example.com")
    create(session, {"A": PASSWORD, "B": PASSWORD})
    made, kept, stock = homes(), counts(session), stocks(session)
    # 시연에서 B가 결제하고 하나를 취소한 것과, A가 결제하다 만 것
    pay_and_cancel_one(session, fake)
    hold(session, EMAILS["A"])
    assert stocks(session) == stock - 2

    reset(session)

    assert stocks(session) == stock
    assert counts(session) == kept
    setup = other.get("/api/me/tryon-setup").json()
    assert setup["body"] is None and setup["person"] is None
    assert not any(c["agreed"] for c in setup["consents"])
    assert homes() == made  # 비밀번호도 그대로다
    reset(session)
    assert (counts(session), stocks(session), homes()) == (kept, stock, made)


def test_실제_상품만_있으면_가상_상품을_되살리지_않고_그것으로_만든다(
    session: Session,
) -> None:
    made = [
        Product(
            name=f"{part} {i}",
            kind=ProductKind.REAL,
            source="musinsa",
            attributes=Attributes(category=Category(part), color=lab(color)),
        )
        for part in ("outer", "top", "bottom")
        for i, color in enumerate([ColorName.BLACK] * 6 + [ColorName.WHITE] * 2)
    ]
    session.add_all(made)
    session.flush()
    items = [OutfitItem(position=i, product_id=made[i * 8].id) for i in range(3)]
    session.add(Outfit(id=uuid4(), name="첫 코디", position=0, items=items))
    session.commit()

    create(session, {"A": PASSWORD, "B": PASSWORD})
    first = homes()
    reset(session)

    kinds = session.scalars(select(Product.kind).distinct()).all()
    assert kinds == [ProductKind.REAL]
    assert first["A"]["clothes"] and first["A"]["clothes"] != first["B"]["clothes"]
    assert homes() == first
    for email in EMAILS.values():
        [saved] = signed_in(email).get("/api/me/outfits").json()
        assert saved["name"] == "첫 코디"


def test_실제_상품만_보이는_시연이면_가상_상품이_있어도_실제_상품으로_만든다(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REAL_PRODUCTS_ONLY", "1")
    seed(session)
    # 여성용 검은 옷이 더 많아도, 남성용 코디에서 시작했으니 남성용에서 고른다
    made = {
        part: [
            Product(
                name=f"{part} {gender.value} {i}",
                kind=ProductKind.REAL,
                source="musinsa",
                gender=gender,
                attributes=Attributes(category=Category(part), color=lab(color)),
            )
            for gender, color, count in (
                (Gender.MALE, ColorName.WHITE, 6),
                (Gender.FEMALE, ColorName.BLACK, 9),
            )
            for i in range(count)
        ]
        for part in ("outer", "top", "bottom")
    }
    session.add_all(product for items in made.values() for product in items)
    session.flush()
    items = [
        OutfitItem(position=i, product_id=found[0].id)
        for i, found in enumerate(made.values())
    ]
    session.add(Outfit(id=uuid4(), name="실제 코디", position=99, items=items))
    session.commit()

    create(session, {"A": PASSWORD, "B": PASSWORD})

    touched = session.execute(
        select(Product.kind, Product.gender)
        .join(Action, Action.product_id == Product.id)
        .distinct()
    ).all()
    assert touched == [(ProductKind.REAL, Gender.MALE)]
    for email in EMAILS.values():
        [saved] = signed_in(email).get("/api/me/outfits").json()
        assert saved["name"] == "실제 코디"
