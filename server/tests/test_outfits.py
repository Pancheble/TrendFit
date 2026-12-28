"""코디 보기, 저장, 한 번에 담기."""

from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_cart import lines, member
from test_products import product

from app.catalog.models import Product, ProductSize
from app.contract import Category, ProductKind
from app.outfit.models import Outfit, OutfitItem
from app.reco.models import Action, ActionKind
from app.seed import seed

OUTFIT = UUID("00000000-0000-4000-8000-0000000000f0")
JACKET = UUID("00000000-0000-4000-8000-0000000000f1")
SKIRT = UUID("00000000-0000-4000-8000-0000000000f2")
LIP = UUID("00000000-0000-4000-8000-0000000000f3")


@pytest.fixture
def look(session: Session) -> list[Product]:
    products = [
        product(
            id=product_id,
            name=name,
            price=price,
            sizes=[
                ProductSize(size=size, position=i, stock=2)
                for i, size in enumerate(sizes)
            ],
        )
        for product_id, name, price, sizes in (
            (JACKET, "재킷", 100_000, ("M", "L")),
            (SKIRT, "치마", 30_000, ("M",)),
            (LIP, "립", 10_000, ("단일",)),
        )
    ]
    items = [OutfitItem(position=i, product=p) for i, p in enumerate(products)]
    session.add(Outfit(id=OUTFIT, name="시험 코디", position=0, items=items))
    session.commit()
    return products


def add(browser: TestClient, sizes: dict[UUID, str], **extra: Any) -> Any:
    body = {"sizes": {str(k): v for k, v in sizes.items()}, **extra}
    return browser.post(f"/api/outfits/{OUTFIT}/cart", json=body)


ALL = {JACKET: "L", SKIRT: "M", LIP: "단일"}


def test_시드는_등록된_상품으로_코디를_만들고_두_번_넣어도_늘지_않는다(
    client: TestClient, session: Session
) -> None:
    def counts() -> list[int | None]:
        return [
            session.scalar(select(func.count()).select_from(table))
            for table in (Outfit, OutfitItem, Product)
        ]

    seed(session)
    first = counts()
    seed(session)
    assert counts() == first

    outfits = client.get("/api/outfits").json()
    assert len(outfits) >= 10
    for outfit in outfits:
        items = outfit["items"]
        assert {p["kind"] for p in items} == {ProductKind.VIRTUAL_SELLER}
        # 한 칸에는 하나만 들어간다
        assert len({p["attributes"]["category"] for p in items}) == len(items)
        assert outfit["total"] == sum(p["price"] for p in items)

    demo = outfits[0]
    assert demo["name"] == "가죽 재킷 코디"
    jacket = demo["items"][0]
    assert jacket["attributes"]["category"] == Category.OUTER
    assert "leather" in jacket["attributes"]["materials"]
    assert all(p["stock"] > 0 for p in demo["items"])


def test_코디의_상품과_지금_가격의_총액이_나온다(
    client: TestClient, session: Session, look: list[Product]
) -> None:
    outfit = client.get(f"/api/outfits/{OUTFIT}").json()
    assert [p["name"] for p in outfit["items"]] == ["재킷", "치마", "립"]
    assert [s["size"] for s in outfit["items"][0]["sizes"]] == ["M", "L"]
    assert (outfit["total"], outfit["available_total"]) == (140_000, 140_000)

    look[0].price = 90_000
    look[1].sizes[0].stock = 0
    session.commit()

    outfit = client.get(f"/api/outfits/{OUTFIT}").json()
    assert (outfit["total"], outfit["available_total"]) == (130_000, 100_000)
    assert client.get(f"/api/outfits/{UUID(int=1)}").status_code == 404


def test_한_번에_담는다(look: list[Product]) -> None:
    me = member("a@example.com")

    cart = add(me, ALL).json()

    assert sorted(lines(cart)) == [
        (str(JACKET), "L", 1, "ok"),
        (str(SKIRT), "M", 1, "ok"),
        (str(LIP), "단일", 1, "ok"),
    ]
    assert cart["total"] == 140_000


def test_품절이_있으면_빼고_담겠다고_해야_담긴다(
    session: Session, look: list[Product]
) -> None:
    me = member("a@example.com")
    look[1].sizes[0].stock = 0
    session.commit()

    refused = add(me, ALL)
    assert refused.status_code == 409
    assert "품절" in refused.json()["detail"]
    assert me.get("/api/me/cart").json()["groups"] == []

    cart = add(me, {JACKET: "M", LIP: "단일"}, skip_sold_out=True).json()
    assert sorted(lines(cart)) == [
        (str(JACKET), "M", 1, "ok"),
        (str(LIP), "단일", 1, "ok"),
    ]


@pytest.mark.parametrize(
    "sizes",
    [
        {JACKET: "M", SKIRT: "M"},  # 립의 사이즈가 없다
        {JACKET: "M", SKIRT: "M", LIP: "XL"},  # 없는 사이즈
    ],
)
def test_하나라도_담을_수_없으면_아무것도_담지_않는다(
    look: list[Product], sizes: dict[UUID, str]
) -> None:
    me = member("a@example.com")

    assert add(me, sizes).status_code in (404, 409)
    assert me.get("/api/me/cart").json()["groups"] == []


def test_이미_담은_수량까지_합쳐_재고를_넘으면_아무것도_담지_않는다(
    look: list[Product],
) -> None:
    me = member("a@example.com")
    held = {"product_id": str(LIP), "size": "단일", "quantity": 2}
    assert me.post("/api/me/cart", json=held).status_code == 200

    over = add(me, ALL)

    assert over.status_code == 409
    assert over.json()["detail"].startswith("립:")
    assert lines(me.get("/api/me/cart").json()) == [(str(LIP), "단일", 2, "ok")]


def test_고른_사이즈만_품절이면_담지_않는다(
    session: Session, look: list[Product]
) -> None:
    me = member("a@example.com")
    look[0].sizes[1].stock = 0
    session.commit()

    assert add(me, ALL).status_code == 409
    assert me.get("/api/me/cart").json()["groups"] == []


def test_모두_품절이면_담지_않고_가격은_받지_않는다(
    session: Session, look: list[Product]
) -> None:
    me = member("a@example.com")
    assert add(me, ALL, total=1).status_code == 422

    for item in look:
        for size in item.sizes:
            size.stock = 0
    session.commit()

    assert add(me, {}, skip_sold_out=True).status_code == 409


def test_코디를_저장하고_취소한다(look: list[Product]) -> None:
    me = member("a@example.com")

    for _ in range(2):  # 두 번 저장해도 하나다
        assert me.put(f"/api/me/outfits/{OUTFIT}").status_code == 204
    assert [o["id"] for o in me.get("/api/me/outfits").json()] == [str(OUTFIT)]

    assert me.delete(f"/api/me/outfits/{OUTFIT}").status_code == 204
    assert me.get("/api/me/outfits").json() == []
    assert me.put(f"/api/me/outfits/{UUID(int=1)}").status_code == 404


def test_로그인과_남의_저장(client: TestClient, look: list[Product]) -> None:
    assert client.get("/api/me/outfits").status_code == 401
    assert client.put(f"/api/me/outfits/{OUTFIT}").status_code == 401
    assert client.delete(f"/api/me/outfits/{OUTFIT}").status_code == 401
    assert add(client, ALL).status_code == 401

    owner, other = member("a@example.com"), member("b@example.com")
    owner.put(f"/api/me/outfits/{OUTFIT}")

    assert other.get("/api/me/outfits").json() == []
    assert other.delete(f"/api/me/outfits/{OUTFIT}").status_code == 204
    assert len(owner.get("/api/me/outfits").json()) == 1


def cart_actions(session: Session) -> list[tuple[str, UUID, int]]:
    session.rollback()  # 다른 연결이 commit한 것을 새로 읽는다
    return [
        (a.kind, a.product_id, a.detail["quantity"])
        for a in session.scalars(select(Action).order_by(Action.id))
        if a.product_id is not None and a.kind.startswith("cart_")
    ]


def test_한_번에_담으면_줄마다_행동이_남고_실패하면_남지_않는다(
    session: Session, look: list[Product]
) -> None:
    me = member("a@example.com")
    held = {"product_id": str(LIP), "size": "단일", "quantity": 2}
    me.post("/api/me/cart", json=held)
    before = cart_actions(session)
    assert before == [(ActionKind.CART_ADD, LIP, 2)]

    # 립이 재고를 넘어, 먼저 담긴 재킷과 치마의 기록도 함께 되돌아간다
    assert add(me, ALL).status_code == 409
    assert cart_actions(session) == before

    me.delete(f"/api/me/cart/{LIP}?size=단일")
    add(me, ALL)
    add(me, ALL)
    added = cart_actions(session)[len(before) + 1 :]
    assert added == [
        (kind, product_id, quantity)
        for kind, quantity in ((ActionKind.CART_ADD, 1), (ActionKind.CART_CHANGE, 2))
        for product_id in (JACKET, SKIRT, LIP)
    ]


def test_가격_없는_상품은_총액에서_빠지고_빼고_담을_수_있다(
    client: TestClient, session: Session, look: list[Product]
) -> None:
    look[1].list_price = look[1].price = None
    session.commit()
    outfit = client.get(f"/api/outfits/{OUTFIT}").json()
    assert (outfit["total"], outfit["available_total"]) == (110_000, 110_000)

    me = member("a@example.com")
    refused = add(me, ALL)
    assert refused.status_code == 409
    assert "살 수 없는 상품" in refused.json()["detail"]
    cart = add(me, ALL, skip_sold_out=True).json()
    assert {line[0] for line in lines(cart)} == {str(JACKET), str(LIP)}
