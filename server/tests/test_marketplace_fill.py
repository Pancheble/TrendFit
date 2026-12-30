"""이미 등록한 쇼핑몰 상품의 빈 가격과 성별을 채우고, 다시 등록해도 지우지 않는다."""

from datetime import date
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.catalog.marketplace import Filled, fill_known, register
from app.catalog.marketplace import product as market_product
from app.catalog.models import Product
from app.contract import Category, Gender

URL = "https://www.musinsa.com/products/100"
HEAD = "source,source_product_id,source_url,price,list_price,gender,fetched_on"
ROW = f"musinsa,100,{URL},39000,52000,male,2026-12-29"


def shirt(price: str = "") -> Product:
    meta = {
        "og:title": "옥스포드 셔츠",
        "og:image": "https://image.example/1.jpg",
        "product:price:currency": "KRW",
        "product:price:amount": price,
    }
    return market_product(URL, Category.TOP, meta, "", ["https://image.example/2.jpg"])


def table(folder: Path, *rows: str) -> Path:
    path = folder / "known.csv"
    path.write_text("\n".join([HEAD, *rows]), encoding="utf-8-sig")
    return path


@pytest.fixture
def number(session: Session) -> UUID:
    return register(session, shirt())


def test_빈_가격과_성별만_채우고_본_날을_함께_적는다(
    client: TestClient, session: Session, number: UUID, tmp_path: Path
) -> None:
    before = client.get(f"/api/products/{number}").json()
    assert fill_known(session, table(tmp_path, ROW)) == Filled(1, 1, 0, 0)
    after = client.get(f"/api/products/{number}").json()
    changed = {key for key in after if after[key] != before[key]}
    assert changed == {"price", "list_price", "gender", "source"}
    assert (after["price"], after["list_price"]) == (39000, 52000)
    assert after["source"]["fetched_on"] == "2026-12-29"
    # 재고는 여전히 모른다
    assert (after["stock"], after["stock_known"]) == (0, False)
    for low, found in ((0, 1), (40000, 0)):
        params = {"min_price": low, "max_price": low + 39000}
        assert client.get("/api/products", params=params).json()["total"] == found
    # 다시 돌려도 그대로다
    assert fill_known(session, table(tmp_path, ROW)) == Filled(0, 0, 0, 0)


def test_아는_가격은_바꾸지_않고_없는_상품은_새로_넣지_않는다(
    session: Session, number: UUID, tmp_path: Path
) -> None:
    register(session, shirt("41000"))
    other = ROW.replace("100", "200")
    assert fill_known(session, table(tmp_path, ROW, other)) == Filled(0, 1, 1, 1)
    item = session.get_one(Product, number)
    assert (item.price, item.gender) == (41000, Gender.MALE)
    assert session.scalar(select(func.count()).select_from(Product)) == 1


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([ROW.replace("musinsa,100", "musinsa,101")], "서로 다릅니다"),
        ([ROW.replace("musinsa,100", "musinsa,10")], "서로 다릅니다"),
        ([ROW.replace("musinsa,100", "ably,100")], "서로 다릅니다"),
        ([ROW.replace("52000", "30000")], "정가가 판매가보다"),
        ([ROW, ROW], "두 번"),
        ([ROW.replace("39000", "0")], "greater than 0"),
    ],
)
def test_어긋난_자료는_하나도_반영하지_않는다(
    session: Session, number: UUID, tmp_path: Path, rows: list[str], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        fill_known(session, table(tmp_path, *rows))
    assert session.get_one(Product, number).price is None


def test_다시_등록할_때_가격을_못_읽으면_알던_가격과_본_날을_남긴다(
    session: Session, number: UUID, tmp_path: Path
) -> None:
    fill_known(session, table(tmp_path, ROW))
    register(session, shirt())
    item = session.get_one(Product, number, populate_existing=True)
    assert (item.price, item.list_price) == (39000, 52000)
    assert item.fetched_on == date(2026, 12, 29)
    # 새 가격을 읽었으면 그 가격과 읽은 날로 바꾼다
    register(session, shirt("35000"))
    item = session.get_one(Product, number, populate_existing=True)
    assert (item.price, item.fetched_on) == (35000, date.today())
