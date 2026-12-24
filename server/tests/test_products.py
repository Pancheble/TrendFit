"""본보기 시험: DB에 준비하고, API를 부르고, 밖에서 보이는 응답만 확인한다."""

from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.contract import Attributes, Category, ProductKind
from app.seed import seed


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
    seed(session)
    seed(session)  # 두 번 넣어도 하나다

    response = client.get("/api/products")

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "id": "00000000-0000-4000-8000-000000000001",
                "kind": "virtual_seller",
                "name": "울 블렌드 싱글 재킷",
                "price": 89000,
                "attributes": {
                    "category": "outer",
                    "color": {"name": "navy", "l": 20, "a": 2, "b": -18},
                    "fit": "regular",
                    "pattern": "solid",
                    "length": "regular",
                    "materials": ["wool", "polyester"],
                    "moods": ["formal", "minimal"],
                },
            }
        ]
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


@pytest.mark.parametrize(
    "wrong",
    [
        {"attributes": {"category": "top", "fit": "아주 큼"}},
        {"kind": None},
        {"price": 0},
    ],
    ids=["속성", "출처", "가격"],
)
def test_잘못된_상품은_저장되지_않는다(
    client: TestClient, session: Session, wrong: dict[str, Any]
) -> None:
    session.add(product(**wrong))
    with pytest.raises((IntegrityError, StatementError)):
        session.commit()

    assert client.get("/api/products").json() == {"items": []}


def test_모델과_마이그레이션이_같다(alembic_config: Config) -> None:
    command.check(alembic_config)
