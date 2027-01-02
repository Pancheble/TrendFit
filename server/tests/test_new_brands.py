from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.contract import Attributes, Category, Gender, ProductKind


def add(
    session: Session, brand: str, count: int, gender: Gender = Gender.UNISEX
) -> None:
    for number in range(count):
        session.add(
            Product(
                kind=ProductKind.REAL,
                name=f"{brand} {number}",
                brand=brand,
                gender=gender,
                image_url="https://example.com/a.jpg",
                attributes=Attributes(category=Category.TOP),
            )
        )


def test_세_개가_안_되는_브랜드는_줄을_만들지_않는다(
    client: TestClient, session: Session
) -> None:
    add(session, "많은곳", 8)
    add(session, "적은곳", 2)
    add(session, "여성복", 3, Gender.FEMALE)
    session.commit()

    def get(**params: str) -> dict[str, int]:
        body = client.get("/api/products/new-by-brand", params=params).json()
        return {g["brand"]: len(g["items"]) for g in body["groups"]}

    assert get() == {"많은곳": 6, "여성복": 3}
    assert get(clothes_for="male") == {"많은곳": 6}
