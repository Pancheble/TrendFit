"""실제 상품만 보이기(REAL_PRODUCTS_ONLY). 화면이 부르는 모든 답에서 상품 번호를 모아 본다."""

from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_audience import put
from test_home import batch, join

from app.catalog.models import Product
from app.contract import ProductKind
from app.outfit.models import Outfit, OutfitItem
from app.reco import ranking
from app.search import index

REAL, VIRTUAL = ProductKind.REAL, ProductKind.VIRTUAL_SELLER
PARTS = ("outer", "top", "bottom", "shoes")


def ids_in(found: Any) -> set[UUID]:
    """답의 어디에 있든 상품처럼 생긴 것(번호와 가격이 함께 있는 것)의 번호."""
    if isinstance(found, list):
        return set().union(*map(ids_in, found))
    if not isinstance(found, dict):
        return set()
    own = {UUID(found["id"])} if {"id", "price", "name"} <= found.keys() else set()
    return own.union(*map(ids_in, found.values()))


class Shop:
    """부위마다 실제 상품과 가상 상품이 하나씩 있고, 신발은 가상 상품뿐인 가게."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.browser, _ = join(session, "a")

        def add(part: str, kind: ProductKind) -> UUID:
            photo = "/api/product-photos/a.jpg"
            return put(session, part, kind=kind, fitting_photo=photo)

        self.real = {part: add(part, REAL) for part in PARTS if part != "shoes"}
        self.fake = {part: add(part, VIRTUAL) for part in PARTS}
        self.other = put(session, "bottom")
        self.clean = self.outfit("실제", self.real["top"], self.real["bottom"])
        # 하나라도 섞이면 섞인 코디다
        self.mixed = self.outfit("섞임", self.real["top"], self.fake["bottom"])

    def outfit(self, name: str, *products: UUID) -> UUID:
        items = [OutfitItem(product_id=p, position=i) for i, p in enumerate(products)]
        made = Outfit(id=uuid4(), name=name, position=0, items=items)
        self.session.add(made)
        self.session.commit()
        return made.id

    def act(self) -> None:
        """둘 다 보고 찜하고 저장한 뒤 배치를 돌린다."""
        for product in (*self.real.values(), *self.fake.values()):
            assert self.browser.get(f"/api/products/{product}").status_code == 200
        for product in (self.real["outer"], self.fake["outer"]):
            url = f"/api/me/wishlist/{product}"
            assert self.browser.put(url).status_code == 204
        for outfit in (self.clean, self.mixed):
            url = f"/api/me/outfits/{outfit}"
            assert self.browser.put(url).status_code == 204
        self.batches()

    def batches(self) -> None:
        self.session.commit()
        ranking.rebuild(self.session)
        batch(self.session)

    def get(self, url: str) -> Any:
        response = self.browser.get(url)
        assert response.status_code == 200, (url, response.text)
        return response.json()

    def kinds(self, found: Any) -> set[ProductKind]:
        rows = self.session.execute(select(Product.id, Product.kind)).all()
        known = {number: kind for number, kind in rows}
        return {known[i] for i in ids_in(found) if i in known}


@pytest.fixture
def shop(session: Session) -> Shop:
    return Shop(session)


@pytest.fixture
def real_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REAL_PRODUCTS_ONLY", "1")


SCREENS = (
    "/api/products",
    "/api/products?ranked=true",
    "/api/home",
    "/api/outfits",
    "/api/me/wishlist",
    "/api/me/outfits",
)


def test_정하지_않으면_가상_상품도_전처럼_나온다(shop: Shop) -> None:
    shop.act()
    for url in SCREENS:
        assert shop.kinds(shop.get(url)) == {REAL, VIRTUAL}, url


def test_실제_상품만_보이기로_하면_어느_화면에도_가상_상품이_없다(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    shop.act()
    monkeypatch.setenv("REAL_PRODUCTS_ONLY", "1")
    # 배치를 다시 돌리기 전에도, 돌린 뒤에도 나오지 않는다
    for again in (False, True):
        if again:
            shop.batches()
        for url in SCREENS:
            assert shop.kinds(shop.get(url)) == {REAL}, url
        shoes = shop.get("/api/products?category=shoes")
        assert (shoes["items"], shoes["total"], shoes["brands"]) == ([], 0, [])
        # 기억한 취향의 근거에도 가상 상품의 이름이 없다
        assert "virtual_seller" not in str(shop.get("/api/me/memory"))
        assert "virtual_seller" not in str(shop.get("/api/home"))


def test_가상_상품만_인기_있으면_인기_구역이_빈다(
    shop: Shop, real_only: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("REAL_PRODUCTS_ONLY")
    shop.get(f"/api/products/{shop.fake['top']}")
    shop.batches()
    assert shop.kinds(shop.get("/api/home")["popular"]) == {VIRTUAL}
    monkeypatch.setenv("REAL_PRODUCTS_ONLY", "1")
    home = shop.get("/api/home")
    assert home["popular"]["items"] == []
    assert [tab["tab"] for tab in home["tabs"]] == ["clothes"]  # 화장품은 가상뿐이다


def test_가상_상품은_열거나_찜하거나_고정할_수_없다(
    shop: Shop, real_only: None
) -> None:
    fake, me = shop.fake["top"], shop.browser
    assert me.get(f"/api/products/{fake}").status_code == 404
    assert me.put(f"/api/me/wishlist/{fake}").status_code == 404
    assert me.get(f"/api/outfits/{shop.mixed}").status_code == 404
    assert me.put(f"/api/me/outfits/{shop.mixed}").status_code == 404
    body = {"pinned": [str(fake)]}
    assert me.post("/api/outfits/compose", json=body).status_code == 409


def test_코디는_부위가_비어도_실제_상품으로만_만들고_합계가_맞는다(
    shop: Shop, real_only: None
) -> None:
    for pinned in ([], [str(shop.real["top"])]):
        made = shop.browser.post("/api/outfits/compose", json={"pinned": pinned})
        assert made.status_code == 200
        assert shop.kinds(made.json()) == {REAL}
        for look in made.json():
            assert look["total"] == sum(item["price"] for item in look["items"])
            assert "shoes" not in {i["attributes"]["category"] for i in look["items"]}


def test_말로_고칠_때도_실제_상품으로만_바꾸고_저장한다(
    shop: Shop, real_only: None
) -> None:
    def post(path: str, bottom: UUID, **body: Any) -> Any:
        items = [str(shop.real["top"]), str(bottom)]
        url = f"/api/outfits/{shop.clean}/{path}"
        return shop.browser.post(url, json={"items": items, **body})

    changed = post("talk", shop.real["bottom"], said="하의를 다른 걸로").json()
    assert changed["items"][1]["id"] == str(shop.other)
    assert changed["total"] == sum(item["price"] for item in changed["items"])
    saved = post("edits", shop.other, id=str(uuid4()))
    assert saved.status_code == 201
    assert shop.kinds(saved.json()) == {REAL}
    fake = post("edits", shop.fake["bottom"], id=str(uuid4()))
    assert fake.status_code == 409


def test_색인이_낡아도_가상_상품은_찾아지지_않는다(
    shop: Shop, search: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    index.run()
    assert shop.kinds(shop.get("/api/search?categories=top")) == {REAL, VIRTUAL}
    monkeypatch.setenv("REAL_PRODUCTS_ONLY", "1")
    for again in (False, True):
        if again:
            index.run()
        found = shop.get("/api/search?categories=top")
        assert shop.kinds(found) == {REAL}
        assert (found["total"], found["real_total"]) == (1, 1)
