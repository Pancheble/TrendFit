from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.contract import Attributes, Category, Gender, ProductKind


def test_홈은_고른_쪽과_공용_옷만_보인다(client: TestClient, session: Session) -> None:
    for gender in (Gender.MALE, Gender.FEMALE, Gender.UNISEX):
        session.add(
            Product(
                kind=ProductKind.REAL,
                name=f"{gender.value} 코트",
                price=30_000,
                gender=gender,
                attributes=Attributes(category=Category.OUTER),
            )
        )
    session.commit()

    params = {"clothes_for": "male"}
    home = client.get("/api/home", params=params).json()
    store = client.get("/api/home/storefront", params=params).json()

    shown = {
        pick["product"]["name"] for tab in home["tabs"] for pick in tab["items"]
    } | {p["name"] for p in store["outers"]["items"]}
    assert shown == {"male 코트", "unisex 코트"}
