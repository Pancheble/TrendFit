"""가상 입점사 상품 등록: 넣은 뒤 DB와 API로 확인한다."""

from collections import Counter

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.catalog.models import Product, ProductSize, Seller
from app.catalog.virtual import build
from app.contract import Category, ProductKind
from app.seed import seed

CLOTHES = {Category.OUTER, Category.TOP, Category.BOTTOM}


def counts(session: Session) -> list[int | None]:
    return [
        session.scalar(select(func.count()).select_from(table))
        for table in (Seller, Product, ProductSize)
    ]


def test_가상_판매자_상품_300개가_들어간다(session: Session) -> None:
    seed(session)
    products = session.scalars(select(Product)).all()

    assert len(products) == 300
    assert {p.kind for p in products} == {ProductKind.VIRTUAL_SELLER}
    assert len({p.seller_id for p in products}) >= 3
    assert len({p.name for p in products}) == 300
    by_category = Counter(p.attributes.category for p in products)
    assert by_category == {
        Category.OUTER: 70,
        Category.BOTTOM: 70,
        Category.LIP: 50,
        Category.TOP: 50,
        Category.SHOES: 24,
        Category.SKINCARE: 22,
        Category.HAIRCARE: 14,
    }

    clothes = [p for p in products if p.attributes.category in CLOTHES]
    assert all(len(p.sizes) > 1 for p in clothes)
    measured = [p for p in clothes if all(s.measurements for s in p.sizes)]
    unmeasured = [p for p in clothes if not any(s.measurements for s in p.sizes)]
    assert len(measured) + len(unmeasured) == len(clothes)
    assert 0 < len(unmeasured) < len(measured)


def test_모든_상품에_그림이_있다(client: TestClient, session: Session) -> None:
    seed(session)
    for url in set(session.scalars(select(Product.image_url))):
        assert url
        response = client.get(url)
        assert response.status_code == 200, url
        assert response.headers["content-type"] == "image/png"


def test_두_번_넣어도_늘지_않고_팔린_재고는_그대로다(
    client: TestClient, session: Session
) -> None:
    seed(session)
    first = counts(session)
    sold = session.scalars(select(ProductSize).where(ProductSize.stock > 0)).first()
    assert sold
    sold.stock = 0
    session.commit()

    seed(session)

    assert counts(session) == first
    session.refresh(sold)
    assert sold.stock == 0
    items = client.get("/api/products").json()["items"]
    assert len(items) == 48
    assert {item["kind"] for item in items} == {"virtual_seller"}


def test_가격_없는_가상_입점사_상품은_이유와_함께_빠진다(
    session: Session, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    sellers, products = build()
    broken = next(p for p in products if p.attributes.category is Category.HAIRCARE)
    broken.price = broken.list_price = None
    monkeypatch.setattr("app.seed.build", lambda: (sellers, products))

    seed(session)

    assert session.scalar(select(func.count()).select_from(Product)) == 299
    assert f"뺀 상품: {broken.name} (가격 없음)" in caplog.text
