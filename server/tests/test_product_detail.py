"""상품 상세: 사이즈별 재고와 실측."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_products import product

from app.catalog.models import Measurements, ProductSize, Seller
from app.contract import ProductKind


def test_사이즈마다_재고와_실측이_작은_것부터_나온다(
    client: TestClient, session: Session
) -> None:
    seller = Seller(name="연습옷장")
    session.add(seller)
    session.flush()
    item = product(
        seller_id=seller.id,
        description="편한 셔츠예요.",
        sizes=[
            ProductSize(size="L", position=1, stock=0),
            ProductSize(
                size="M",
                position=0,
                stock=3,
                measurements=Measurements(chest=52, shoulder=44),
            ),
        ],
    )
    session.add(item)
    session.commit()

    body = client.get(f"/api/products/{item.id}").json()

    assert body["seller_name"] == "연습옷장"
    assert body["description"] == "편한 셔츠예요."
    assert [(s["size"], s["stock"]) for s in body["sizes"]] == [("M", 3), ("L", 0)]
    assert body["sizes"][0]["measurements"]["chest"] == 52
    assert body["sizes"][0]["measurements"]["waist"] is None
    assert body["sizes"][1]["measurements"] is None


def test_없는_상품과_합성_상품은_404다(client: TestClient, session: Session) -> None:
    synthetic = product(kind=ProductKind.SYNTHETIC)
    session.add(synthetic)
    session.commit()

    for product_id in (synthetic.id, "00000000-0000-4000-8000-000000000009"):
        assert client.get(f"/api/products/{product_id}").status_code == 404
