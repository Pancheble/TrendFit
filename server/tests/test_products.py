"""본보기 시험: DB에 준비하고, API를 부르고, 밖에서 보이는 응답만 확인한다."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from app.catalog.marketplace import CATALOG, color_in, register
from app.catalog.marketplace import product as market_product
from app.catalog.models import Product, ProductSize
from app.contract import Attributes, Category, Fit, Material, Pattern, ProductKind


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
                "gender": "unknown",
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


def test_쇼핑몰_상품을_다시_등록할_때_없는_값은_전에_확인한_값을_남긴다(
    client: TestClient, session: Session
) -> None:
    first = {
        "source_url": "https://www.musinsa.com/products/123",
        "category": "top",
        "fetched_on": "2026-12-28",
        "name": "니트",
        "image_url": "https://example.org/cover.jpg",
        "price": 10_000,
        "detail_image_urls": ["https://example.org/detail.jpg"],
    }
    more = {
        "brand": "브랜드",
        "list_price": 15_000,
        "description": "겨울 니트",
        "materials": ["wool"],
        "fit": "regular",
    }

    def put(entry: dict[str, object]) -> dict[str, object]:
        [item] = CATALOG.validate_python([entry])
        product_id = register(session, item.to_product())
        body: dict[str, object] = client.get(f"/api/products/{product_id}").json()
        return body

    put({**first, **more})
    # 태깅이 붙인 속성
    row = session.scalars(select(Product)).one()
    row.attributes = row.attributes.model_copy(update={"pattern": Pattern.SOLID})
    session.commit()

    again = put({**first, "price": 12_000})
    assert (again["price"], again["list_price"]) == (12_000, 15_000)
    assert (again["brand"], again["description"]) == ("브랜드", "겨울 니트")
    kept = Attributes.model_validate(again["attributes"])
    assert (kept.materials, kept.fit) == ((Material.WOOL,), Fit.REGULAR)
    assert kept.pattern == Pattern.SOLID

    # 새로 확인한 값은 바꾸고, 새 판매가보다 낮은 옛 정가는 버린다
    changed = put({**first, "price": 20_000, "brand": "새 이름", "fit": "oversized"})
    assert (changed["brand"], changed["list_price"]) == ("새 이름", None)
    assert Attributes.model_validate(changed["attributes"]).fit == Fit.OVERSIZED
    assert client.get("/api/products").json()["total"] == 1


@pytest.mark.parametrize(
    ("name", "color"),
    [
        ("Round Loose Wool Knit (Beige)", "beige"),
        ("브이넥 스웨트셔츠 [브라운]", "brown"),
        ("캐주얼셔츠 슬림핏 베이지_DLS3SHCL643I1", "beige"),
        ("린넨 원피스 베이지 MDOP024BEIGE", "beige"),
        ("시크 블루종", None),
        ("블랙 화이트 배색 니트", None),
        ("와이드 팬츠", None),
    ],
)
def test_쇼핑몰_상품명에_색이_하나만_적혀_있으면_읽는다(
    name: str, color: str | None
) -> None:
    found = color_in(name)
    assert (found and found.name.value) == color
