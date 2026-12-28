"""가상 입점사 상품 등록: 넣은 뒤 DB와 API로 확인한다."""

import re
import subprocess
import sys
from collections import Counter
from unicodedata import normalize

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.catalog.models import Product, ProductSize, Seller
from app.catalog.virtual import build
from app.contract import Category, ProductKind
from app.cosmetics.models import IngredientList, ProductIngredient
from app.cosmetics.sources import SAMPLE
from app.outfit.seed import OUTFITS
from app.seed import seed

CLOTHES = {Category.OUTER, Category.TOP, Category.BOTTOM}


def counts(session: Session) -> list[int | None]:
    return [
        session.scalar(select(func.count()).select_from(table))
        for table in (Seller, Product, ProductSize, ProductIngredient)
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


def test_설명의_조사가_받침에_맞는다() -> None:
    said = {
        found
        for product in build()[1]
        for found in re.findall(r"(\S+?)(이에요|예요)\.", product.description)
    }

    assert {("블루종", "이에요"), ("니트", "예요")} <= said
    closed = {word for word, _ in said if len(normalize("NFD", word[-1])) == 3}
    assert {word for word, ending in said if ending == "이에요"} == closed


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


def test_화장품에는_견본이라고_적은_전성분이_들어간다(session: Session) -> None:
    seed(session)
    lists = session.scalars(select(IngredientList)).all()
    cosmetics = {
        product.id
        for product in session.scalars(select(Product))
        if product.attributes.category
        in (Category.LIP, Category.SKINCARE, Category.HAIRCARE)
    }

    assert {row.source for row in lists} == {SAMPLE}
    assert {row.product_id for row in lists} < cosmetics  # 전성분이 없는 상품도 있다
    assert 0 < sum(not row.complete for row in lists) < len(lists) / 2
    unknown = session.scalars(
        select(ProductIngredient.raw_name)
        .where(ProductIngredient.ingredient.is_(None))
        .distinct()
    ).all()
    assert unknown == ["견본전용추출물"]


def test_상품을_넣는_명령이_혼자_돌아도_코디까지_들어간다(
    session: Session, client: TestClient
) -> None:
    # 앱을 불러오지 않은 새 프로세스라야 빠진 import가 드러난다
    done = subprocess.run(
        [sys.executable, "-m", "app.seed"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0, done.stderr
    assert [o["name"] for o in client.get("/api/outfits").json()] == list(OUTFITS)
