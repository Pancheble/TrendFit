import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.contract import Attributes, Category, Gender, ProductKind


def add(
    session: Session,
    name: str,
    category: Category,
    gender: Gender = Gender.UNKNOWN,
) -> None:
    session.add(
        Product(
            kind=ProductKind.REAL,
            name=name,
            gender=gender,
            attributes=Attributes(category=category),
        )
    )


# 이름마다 들어갈 칸. 실제 상품명에서 헷갈리는 모양을 골랐다
PLACES = [
    ("Sui Stripe Pocket Shirt_Light Blue", Category.TOP, "top.shirt"),
    ("여성 소매포켓 라운드 반팔 티셔츠", Category.TOP, "top.shortsleeve"),
    ("크루 넥 티셔츠", Category.TOP, "top"),
    ("케이블 니트 베스트", Category.TOP, "top.vest"),
    ("Wool Balmacaan Coat_BROWN", Category.OUTER, "outer.coat"),
    ("다운 푸퍼 재킷 베이지", Category.OUTER, "outer.puffer"),
    ("여성 무스탕 하프 코트", Category.OUTER, "outer.mustang"),
    ("알파카 집업 가디건", Category.OUTER, "outer.cardigan"),
    ("데님 미니스커트", Category.BOTTOM, "skirt.mini"),
    ("데님 버뮤다 팬츠", Category.BOTTOM, "pants.shorts"),
    ("기모 스웨트 팬츠", Category.BOTTOM, "training.pants"),
    ("치노 팬츠", Category.BOTTOM, "pants.cotton"),
    ("롱슬리브 미니 원피스", Category.DRESS, "dress.mini"),
]


@pytest.mark.parametrize(("name", "category", "shelf"), PLACES)
def test_a_product_is_on_exactly_one_shelf(
    client: TestClient, session: Session, name: str, category: Category, shelf: str
) -> None:
    add(session, name, category)
    session.commit()

    def found(menu: str) -> int:
        return int(client.get("/api/products", params={"menu": menu}).json()["total"])

    assert found(shelf) == 1
    section = shelf.split(".")[0]
    assert found(section) == 1
    assert found("jewelry") == 0


def test_menu_and_side_narrow_together(client: TestClient, session: Session) -> None:
    add(session, "남성 후드티", Category.TOP, Gender.MALE)
    add(session, "여성 후드티", Category.TOP, Gender.FEMALE)
    add(session, "공용 후드티", Category.TOP, Gender.UNISEX)
    session.commit()

    response = client.get(
        "/api/products", params={"menu": "top.hoodie", "clothes_for": "male"}
    )

    assert {p["name"] for p in response.json()["items"]} == {
        "남성 후드티",
        "공용 후드티",
    }


def test_unknown_menu_is_rejected(client: TestClient) -> None:
    assert client.get("/api/products", params={"menu": "top.x"}).status_code == 422
