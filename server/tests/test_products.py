"""본보기 시험: DB에 준비하고, API를 부르고, 밖에서 보이는 응답만 확인한다."""

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from app.catalog.marketplace import CatalogEntry, register
from app.catalog.marketplace import product as market_product
from app.catalog.models import Product, ProductSize
from app.contract import Attributes, Category, Gender, ProductKind


def product(**overrides: Any) -> Product:
    values: dict[str, Any] = {
        "kind": ProductKind.REAL,
        "name": "셔츠",
        "price": 30_000,
        "attributes": Attributes(category=Category.TOP),
    }
    return Product(**values | overrides)


def test_상품의_이름과_가격과_속성이_나온다(
    client: TestClient, session: Session
) -> None:
    attributes = {
        "category": "outer",
        "color": {"name": "navy", "l": 20, "a": 2, "b": -18},
        "fit": "regular",
        "pattern": "solid",
        "length": "regular",
        "materials": ["wool", "polyester"],
        "moods": ["formal", "minimal"],
    }
    session.add(
        product(
            id=UUID("00000000-0000-4000-8000-000000000001"),
            list_price=40_000,
            brand="연습옷장",
            image_url="/api/product-images/jacket-navy-solid.png",
            attributes=Attributes.model_validate(attributes),
            sizes=[
                ProductSize(size="S", position=0, stock=2),
                ProductSize(size="M", position=1, stock=1),
            ],
        )
    )
    session.commit()

    response = client.get("/api/products")

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "id": "00000000-0000-4000-8000-000000000001",
                "kind": "real",
                "name": "셔츠",
                "price": 30000,
                "list_price": 40000,
                "brand": "연습옷장",
                "image_url": "/api/product-images/jacket-navy-solid.png",
                "attributes": attributes,
                "stock": 3,
            }
        ],
        "total": 1,
        "real_total": 1,
        "brands": ["연습옷장"],
        "ranked_at": None,
    }


def test_합성_상품은_나오지_않는다(client: TestClient, session: Session) -> None:
    session.add_all(
        [
            product(name="실제", kind=ProductKind.REAL),
            product(name="가상 입점사", kind=ProductKind.VIRTUAL_SELLER),
            product(name="합성", kind=ProductKind.SYNTHETIC),
        ]
    )
    session.commit()

    items = client.get("/api/products").json()["items"]

    assert {item["name"] for item in items} == {"실제", "가상 입점사"}


def names(client: TestClient, **params: Any) -> list[str]:
    response = client.get("/api/products", params=params)
    assert response.status_code == 200, response.text
    return [item["name"] for item in response.json()["items"]]


def catalog(session: Session) -> None:
    """셔츠(품절, 정가), 코트(세일 10%), 립(세일 50%). 뒤로 갈수록 새 상품이다."""

    def item(
        name: str, day: int, category: str, color: str, stock: int, **values: Any
    ) -> Product:
        attributes = {
            "category": category,
            "color": {"name": color, "l": 50, "a": 0, "b": 0},
        }
        return product(
            name=name,
            created_at=datetime(2026, 12, day, tzinfo=UTC),
            attributes=Attributes.model_validate(attributes),
            sizes=[ProductSize(size="M", position=0, stock=stock)],
            **values,
        )

    session.add_all(
        [
            item("셔츠", 1, "top", "white", 0, price=30_000, brand="가"),
            item(
                "코트",
                2,
                "outer",
                "navy",
                5,
                price=90_000,
                list_price=100_000,
                brand="나",
            ),
            item("립", 3, "lip", "red", 5, price=10_000, list_price=20_000, brand="가"),
        ]
    )
    session.commit()


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({}, ["립", "코트", "셔츠"]),
        ({"category": "outer"}, ["코트"]),
        ({"brand": "가"}, ["립", "셔츠"]),
        ({"color": "navy"}, ["코트"]),
        ({"min_price": 30_000, "max_price": 90_000}, ["코트", "셔츠"]),
        ({"in_stock": True}, ["립", "코트"]),
        ({"sale": True}, ["립", "코트"]),
        ({"sort": "new"}, ["립", "코트", "셔츠"]),
        ({"sort": "price_asc"}, ["립", "셔츠", "코트"]),
        ({"sort": "discount"}, ["립", "코트", "셔츠"]),
        ({"offset": 2}, ["셔츠"]),
        ({"category": "bag"}, []),
    ],
)
def test_조건으로_좁히고_정렬한다(
    client: TestClient,
    session: Session,
    params: dict[str, Any],
    expected: list[str],
) -> None:
    catalog(session)

    assert names(client, **params) == expected


def test_전체_수와_브랜드_목록을_준다(client: TestClient, session: Session) -> None:
    catalog(session)

    body = client.get("/api/products", params={"brand": "나", "offset": 1}).json()
    assert (body["items"], body["total"], body["brands"]) == ([], 1, ["가", "나"])
    outer = client.get("/api/products", params={"category": "outer"}).json()
    assert outer["brands"] == ["나"]


@pytest.mark.parametrize(
    "wrong",
    [
        {"attributes": {"category": "top", "fit": "아주 큼"}},
        {"kind": None},
        {"price": 0},
        {"price": None, "kind": ProductKind.VIRTUAL_SELLER},
        {"list_price": 20_000},
        {"sizes": [ProductSize(size="M", position=0, stock=-1)]},
    ],
    ids=["속성", "출처", "가격", "가상 입점사는 가격 필수", "정가", "재고"],
)
def test_잘못된_상품은_저장되지_않는다(
    client: TestClient, session: Session, wrong: dict[str, Any]
) -> None:
    session.add(product(**wrong))
    with pytest.raises((IntegrityError, StatementError)):
        session.commit()

    assert client.get("/api/products").json()["items"] == []


def test_모델과_마이그레이션이_같다(alembic_config: Config) -> None:
    command.check(alembic_config)


def test_쇼핑몰_상품은_판매가와_상세_사진을_저장하고_재등록해도_한_건이다(
    client: TestClient, session: Session
) -> None:
    meta = {
        "og:title": "니트",
        "og:image": "https://example.org/cover.jpg",
        "product:brand": "브랜드",
        "product:price:normal_price": "15000",
    }
    image = "https://example.org/detail.jpg"
    for url in (
        "https://m.a-bly.com/goods/123/install",
        "https://mobile.a-bly.com/goods/123",
    ):
        item = market_product(
            url,
            Category.TOP,
            meta,
            "니트\n15,000원\n30%\n10,500원\n추천 상품 3,000원",
            [meta["og:image"], image],
        )
        product_id = register(session, item)
    assert client.get("/api/products").json()["total"] == 1
    detail = client.get(f"/api/products/{product_id}").json()
    assert detail["price"] == 10500
    assert detail["brand"] is None and detail["list_price"] is None
    assert detail["detail_image_urls"] == [image]


def test_상품_페이지를_다시_읽어도_알던_성별은_남는다(session: Session) -> None:
    url, photo = "https://www.musinsa.com/products/1", "https://image.example.com/1.jpg"
    detail = "https://image.example.com/2.jpg"
    entry = CatalogEntry(
        source_url=url,
        category=Category.TOP,
        fetched_on=date(2026, 12, 30),
        name="셔츠",
        image_url=photo,
        price=10_000,
        detail_image_urls=[detail],
        gender=Gender.MALE,
    )
    product_id = register(session, entry.to_product())
    again = market_product(
        url, Category.TOP, {"og:title": "셔츠", "og:image": photo}, "", [detail]
    )
    register(session, again)

    session.expire_all()
    assert session.get_one(Product, product_id).gender is Gender.MALE
