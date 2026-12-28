"""찜과 장바구니."""

import secrets
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_products import product

from app.catalog.models import Product, ProductSize, Seller
from app.main import app

PASSWORD = secrets.token_urlsafe(12)
SHIRT = UUID("00000000-0000-4000-8000-00000000000a")
COAT = UUID("00000000-0000-4000-8000-00000000000b")


def member(email: str) -> TestClient:
    browser = TestClient(app, base_url="https://testserver")
    joined = browser.post("/api/signup", json={"email": email, "password": PASSWORD})
    assert joined.status_code == 201
    return browser


@pytest.fixture
def shirt(session: Session) -> Product:
    seller = Seller(name="연습옷장")
    session.add(seller)
    session.flush()
    item = product(
        id=SHIRT,
        price=30_000,
        list_price=40_000,
        seller_id=seller.id,
        sizes=[
            ProductSize(size="M", position=0, stock=3),
            ProductSize(size="L", position=1, stock=0),
        ],
    )
    session.add(item)
    session.add(
        product(
            id=COAT,
            name="코트",
            price=100_000,
            sizes=[ProductSize(size="M", position=0, stock=5)],
        )
    )
    session.commit()
    return item


def add(
    browser: TestClient, product_id: UUID = SHIRT, size: str = "M", quantity: int = 1
) -> Any:
    return browser.post(
        "/api/me/cart",
        json={"product_id": str(product_id), "size": size, "quantity": quantity},
    )


def lines(cart: dict[str, Any]) -> list[tuple[str, str, int, str]]:
    return [
        (line["product_id"], line["size"], line["quantity"], line["status"])
        for group in cart["groups"]
        for line in group["items"]
    ]


def test_로그인하지_않으면_찜과_장바구니를_쓸_수_없다(client: TestClient) -> None:
    assert client.get("/api/me/cart").status_code == 401
    assert client.get("/api/me/wishlist").status_code == 401
    assert client.put(f"/api/me/wishlist/{SHIRT}").status_code == 401
    assert add(client).status_code == 401


def test_찜하고_취소한다(shirt: Product) -> None:
    me = member("a@example.com")

    for product_id in (SHIRT, COAT, SHIRT):  # 두 번 찜해도 하나다
        assert me.put(f"/api/me/wishlist/{product_id}").status_code == 204
    assert [p["id"] for p in me.get("/api/me/wishlist").json()] == [
        str(COAT),
        str(SHIRT),
    ]

    assert me.delete(f"/api/me/wishlist/{COAT}").status_code == 204
    assert [p["id"] for p in me.get("/api/me/wishlist").json()] == [str(SHIRT)]
    assert me.put(f"/api/me/wishlist/{UUID(int=1)}").status_code == 404


def test_합계는_지금_가격으로_계산하고_판매자별로_나눈다(
    session: Session, shirt: Product
) -> None:
    me = member("a@example.com")
    assert add(me, quantity=2).status_code == 200
    cart = add(me, COAT).json()
    assert [(g["seller_name"], g["total"]) for g in cart["groups"]] == [
        ("연습옷장", 60_000),
        (None, 100_000),
    ]
    assert (cart["count"], cart["list_total"], cart["discount"], cart["total"]) == (
        2,
        180_000,
        20_000,
        160_000,
    )

    shirt.price = 35_000
    session.commit()

    assert me.get("/api/me/cart").json()["total"] == 170_000


def test_화면이_보낸_가격은_받지_않는다(shirt: Product) -> None:
    me = member("a@example.com")
    sent = {"product_id": str(SHIRT), "size": "M", "quantity": 1, "price": 1}

    assert me.post("/api/me/cart", json=sent).status_code == 422
    assert me.get("/api/me/cart").json()["total"] == 0


def test_같은_상품과_사이즈를_두_번_담으면_수량을_더한다(shirt: Product) -> None:
    me = member("a@example.com")
    add(me)
    cart = add(me, quantity=2).json()

    assert lines(cart) == [(str(SHIRT), "M", 3, "ok")]
    # 더한 수량이 재고를 넘으면 그대로 둔다
    over = add(me)
    assert over.status_code == 409
    assert "3개" in over.json()["detail"]
    assert lines(me.get("/api/me/cart").json()) == [(str(SHIRT), "M", 3, "ok")]


def test_품절이나_재고보다_많이는_담을_수_없다(shirt: Product) -> None:
    me = member("a@example.com")

    assert add(me, size="L").status_code == 409
    assert add(me, quantity=4).status_code == 409
    assert add(me, size="XXL").status_code == 404
    assert add(me, quantity=0).status_code == 422
    assert me.get("/api/me/cart").json()["groups"] == []


def test_담은_뒤_품절되거나_재고가_줄면_합계에서_빠진다(
    session: Session, shirt: Product
) -> None:
    me = member("a@example.com")
    add(me, quantity=2)
    add(me, COAT, quantity=1)

    shirt.sizes[0].stock = 1
    session.commit()
    cart = me.get("/api/me/cart").json()
    assert lines(cart)[0] == (str(SHIRT), "M", 2, "short")
    assert (cart["count"], cart["total"], cart["discount"]) == (1, 100_000, 0)

    shirt.sizes[0].stock = 0
    session.commit()
    cart = me.get("/api/me/cart").json()
    assert lines(cart)[0] == (str(SHIRT), "M", 2, "sold_out")
    assert cart["total"] == 100_000


def test_수량을_바꾸고_고르기를_풀고_뺀다(shirt: Product) -> None:
    me = member("a@example.com")
    add(me)
    url = f"/api/me/cart/{SHIRT}?size=M"

    assert me.patch(url, json={"quantity": 3}).json()["total"] == 90_000
    assert me.patch(url, json={"quantity": 4}).status_code == 409
    assert me.patch(url, json={"selected": False}).json()["total"] == 0
    assert me.delete(url).json()["groups"] == []
    assert me.patch(url, json={"quantity": 1}).status_code == 404


def test_남의_찜과_장바구니는_보거나_고칠_수_없다(shirt: Product) -> None:
    owner, other = member("a@example.com"), member("b@example.com")
    owner.put(f"/api/me/wishlist/{SHIRT}")
    add(owner, quantity=2)
    url = f"/api/me/cart/{SHIRT}?size=M"

    assert other.get("/api/me/wishlist").json() == []
    assert other.get("/api/me/cart").json()["groups"] == []
    assert other.patch(url, json={"quantity": 1}).status_code == 404
    other.delete(url)
    other.delete(f"/api/me/wishlist/{SHIRT}")

    assert len(owner.get("/api/me/wishlist").json()) == 1
    assert lines(owner.get("/api/me/cart").json()) == [(str(SHIRT), "M", 2, "ok")]


def test_가격_없는_상품은_찜은_되고_담기는_거절된다(
    session: Session, shirt: Product
) -> None:
    real = UUID(int=1)
    sizes = [ProductSize(size="M", position=0, stock=5)]
    session.add(product(id=real, name="실제", price=None, sizes=sizes))
    session.commit()
    me = member("a@example.com")

    assert me.put(f"/api/me/wishlist/{real}").status_code == 204
    assert me.get("/api/me/wishlist").json()[0]["price"] is None
    for size in ("M", "없는 사이즈"):
        response = add(me, real, size)
        assert response.status_code == 409
        assert "가격 정보가 없어서" in response.json()["detail"]
    assert me.get("/api/me/cart").json()["groups"] == []


def test_담은_뒤에_가격이_없어지면_합계와_주문에서_빠진다(
    session: Session, shirt: Product
) -> None:
    me = member("a@example.com")
    add(me)
    add(me, COAT)
    session.get_one(Product, COAT).price = None
    session.commit()

    cart = me.get("/api/me/cart").json()
    assert (str(COAT), "M", 1, "no_price") in lines(cart)
    assert (cart["count"], cart["total"], cart["list_total"]) == (1, 30_000, 40_000)
    changed = me.patch(f"/api/me/cart/{COAT}?size=M", json={"quantity": 2})
    assert changed.status_code == 409
