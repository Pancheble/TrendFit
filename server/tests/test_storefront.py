"""홈에서 모두에게 같은 구역과, 뷰티 하나로 묶은 분류."""

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session
from test_compose import put
from test_ranking import people

from app.agent.change import Change, apply
from app.agent.listen import understand
from app.catalog.models import ProductSize
from app.contract import BEAUTY, Category, Shelf, categories_of
from app.outfit.models import Outfit, OutfitItem
from app.reco import ranking, storefront
from app.reco.log import record
from app.reco.models import ActionKind
from app.search.reader import SearchConditions, read
from app.trend.models import PhotoTrend, Trend, TrendType

WINTER = datetime(2026, 12, 30, tzinfo=UTC)
SUMMER = datetime(2026, 7, 1, tzinfo=UTC)


@pytest.fixture(autouse=True)
def winter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(storefront, "now", lambda: WINTER)


def look(client: TestClient) -> dict[str, Any]:
    response = client.get("/api/home/storefront")
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


def names(items: list[dict[str, Any]]) -> list[str]:
    return [item["name"] for item in items]


def like(session: Session, *products: UUID) -> None:
    """앞의 상품일수록 많은 사람이 본다."""
    fans = people(session, len(products))
    for at, product_id in enumerate(products):
        for fan in fans[at:]:
            record(session, fan, ActionKind.VIEW, product_id)
    session.commit()
    ranking.rebuild(session)


def outfit(session: Session, number: int, name: str, *products: UUID) -> None:
    items = [OutfitItem(position=i, product_id=p) for i, p in enumerate(products)]
    session.add(Outfit(id=UUID(int=number), name=name, position=number, items=items))
    session.commit()


def worn(session: Session, name: str) -> None:
    session.add(
        PhotoTrend(
            name=name,
            share_before=0.1,
            share_now=0.2,
            posts=20,
            sure=True,
            judged_at=WINTER,
        )
    )
    session.commit()


def unknown_stock(session: Session, product_id: UUID) -> None:
    session.execute(delete(ProductSize).where(ProductSize.product_id == product_id))
    session.commit()


def test_상품이_없으면_모든_구역이_비어_있다(
    client: TestClient, session: Session
) -> None:
    found = look(client)

    assert found["ranked_at"] is None
    for name in ("ranking", "shortcuts", "looks", "bands"):
        assert found[name] == []
    assert found["outers"]["items"] == found["beauty"]["items"] == []


def test_랭킹은_기록이_있는_상품만_여섯까지다(
    client: TestClient, session: Session
) -> None:
    made = [put(session, "top", name=f"셔츠 {i}") for i in range(8)]
    assert look(client)["ranking"] == []

    like(session, *made[:7])

    found = look(client)
    assert names(found["ranking"]) == [f"셔츠 {i}" for i in range(6)]
    assert found["ranked_at"] is not None


def test_가격대마다_가격을_아는_상품만_인기순으로_보인다(
    client: TestClient, session: Session
) -> None:
    put(session, "top", name="가격 없음", price=None)
    assert look(client)["bands"] == []

    for price in (30_000, 30_001, 49_999, 50_000, 99_999, 100_000):
        put(session, "top", name=f"{price}", price=price)
    popular = put(session, "top", name="인기", price=60_000)
    unknown_stock(session, popular)  # 재고를 몰라도 가격이 있으면 보인다
    like(session, popular)

    found = look(client)["bands"]
    assert [(b["min_price"], b["max_price"]) for b in found] == list(storefront.BANDS)
    assert [{*names(b["items"])} for b in found] == [
        {"30000"},
        {"30001", "49999"},
        {"인기", "50000", "99999"},
        {"100000"},
    ]
    assert found[2]["items"][0]["name"] == "인기"
    # 나머지는 새로 들어온 순서일 뿐 인기가 아니다
    assert [b["ranked"] for b in found] == [0, 0, 1, 0]


def test_뷰티_구역에는_세_카테고리가_함께_나온다(
    client: TestClient, session: Session
) -> None:
    for category in ("lip", "skincare", "haircare", "top"):
        put(session, category, name=category)

    assert {*names(look(client)["beauty"]["items"])} == {"lip", "skincare", "haircare"}


def test_겨울에는_겨울_아우터만_모으고_다른_계절에는_모든_아우터다(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    put(session, "outer", name="바람막이")
    found = look(client)
    assert found["winter"]
    # 겨울 아우터가 없으면 겨울 것이라고 하지 않는다
    assert (names(found["outers"]["items"]), found["outers"]["kinds"]) == (
        ["바람막이"],
        [],
    )

    put(session, "outer", name="울 코트")
    put(session, "top", name="코트처럼 긴 셔츠")
    found = look(client)["outers"]
    assert names(found["items"]) == ["울 코트"]
    assert found["kinds"] == ["coat", "puffer", "fleece"]

    monkeypatch.setattr(storefront, "now", lambda: SUMMER)
    found = look(client)
    assert not found["winter"]
    assert {*names(found["outers"]["items"])} == {"바람막이", "울 코트"}
    assert found["outers"]["kinds"] == []


def test_종류_바로가기는_사진이_있는_상품이_있을_때만_보인다(
    client: TestClient, session: Session
) -> None:
    put(session, "outer", name="겨울 코트", image_url="/a.png")  # 울 코트가 아니다
    put(session, "outer", name="레더 재킷")  # 사진이 없다
    put(session, "bottom", name="세미 와이드핏 슬랙스", image_url="/b.png")
    assert look(client)["shortcuts"] == [
        {
            "name": "와이드 슬랙스",
            "kind": "slacks",
            "word": "와이드",
            "image_url": "/b.png",
        }
    ]

    put(session, "outer", name="울 블랙 코트", image_url="/c.png")
    assert names(look(client)["shortcuts"]) == ["와이드 슬랙스", "울 코트"]


def test_뜨는_코디는_유행하는_옷이_많이_든_것부터고_이름만_준다(
    client: TestClient, session: Session
) -> None:
    skirt = put(session, "bottom", name="미디 스커트")
    jacket = put(session, "outer", name="레더 블루종")
    shirt = put(session, "top", name="셔츠")
    pants = put(session, "bottom", name="바지")
    gone = put(session, "outer", name="품절 레더 재킷", stock=0)
    unknown = put(session, "top", name="재고 모르는 니트")
    unknown_stock(session, unknown)
    outfit(session, 1, "유행 없음", shirt, pants)
    outfit(session, 2, "하나", skirt, unknown)
    outfit(session, 3, "둘", jacket, skirt)
    outfit(session, 4, "품절", gone, skirt)

    plain = look(client)["looks"]
    assert [one["name"] for one in plain][:2] == ["유행 없음", "하나"]
    assert all(one["trends"] == [] for one in plain)

    worn(session, "롱스커트")
    session.add(
        Trend(
            keyword="레더 블루종",
            type=TrendType.STEADY,
            score=80,
            reason="시험",
            year_on_year=50,
            week=date(2026, 12, 14),
            judged_at=WINTER,
        )
    )
    session.commit()

    found = look(client)["looks"]
    # "하나"는 앞의 코디와 치마가 겹쳐서 뒤로 간다. 품절이 있는 코디는 없다
    assert [one["name"] for one in found] == ["둘", "유행 없음", "하나"]
    assert found[0]["trends"] == [
        {"name": "레더 블루종", "photo": False},
        {"name": "롱스커트", "photo": True},
    ]


def test_미리_묶은_코디가_없으면_유행하는_상품에_맞춰_만든다(
    client: TestClient, session: Session
) -> None:
    for part in ("top", "shoes"):
        put(session, part, name=part)
    jacket = put(session, "outer", name="레더 재킷")
    put(session, "bottom", name="미디 스커트")
    assert look(client)["looks"] == []  # 유행이 없으면 만들지 않는다

    worn(session, "가죽 재킷")
    [made] = look(client)["looks"]
    assert (made["id"], made["name"]) == (None, "가죽 재킷 코디")
    assert made["items"][0]["id"] == str(jacket)
    assert made["total"] == 10_000 * len(made["items"]) > 10_000
    assert made["trends"] == [{"name": "가죽 재킷", "photo": True}]


# ---------- 뷰티 하나로 묶은 분류 ----------
def test_모든_카테고리가_분류_하나에_든다() -> None:
    menu = [shelf for shelf in Shelf if shelf is not Shelf.LIP]
    inside = [category for shelf in menu for category in categories_of(shelf)]
    assert sorted(inside) == sorted(Category)


@pytest.mark.parametrize("category", ["beauty", "skincare", "haircare"])
def test_목록은_뷰티_하나로_거르고_예전_이름도_받는다(
    client: TestClient, session: Session, category: str
) -> None:
    for part in ("lip", "skincare", "haircare", "top"):
        put(session, part, name=part)
    for more in ({}, {"sort": "new"}):
        found = client.get("/api/products", params={"category": category, **more})
        assert {*names(found.json()["items"])} == {*BEAUTY}
    for other in ("ranked", "sale"):
        found = client.get("/api/products", params={"category": category, other: True})
        assert found.status_code == 200
    assert client.get("/api/products?category=sock").status_code == 422


@pytest.mark.parametrize(
    "said", ["뷰티", "화장품", "메이크업", "스킨케어", "헤어케어", "기초 화장품"]
)
@pytest.mark.parametrize(
    "hear",
    [
        lambda said: read(said).reading.conditions,
        lambda said: understand(said, SearchConditions()).conditions,
    ],
)
def test_화장품을_말로_찾으면_뷰티다(
    hear: Callable[[str], SearchConditions], said: str
) -> None:
    assert hear(f"{said} 보여 줘") == SearchConditions(categories=(Shelf.BEAUTY,))


def test_예전_조건의_값은_뷰티_하나로_읽는다() -> None:
    old = SearchConditions.model_validate({"categories": ["skincare", "haircare"]})
    assert old.categories == (Shelf.BEAUTY,)


@pytest.mark.parametrize(
    ("before", "change", "after"),
    [
        # 립과 틴트는 뷰티 안에 있다
        ({"kinds": ["tint", "knit"]}, {"remove": ["beauty"]}, {"kinds": ["knit"]}),
        ({"categories": ["lip"]}, {"remove": ["beauty"]}, {}),
        ({"kinds": ["tint"]}, {"add": ["beauty"]}, {"categories": ["beauty"]}),
        ({"categories": ["lip"]}, {"add": ["beauty"]}, {"categories": ["beauty"]}),
        (
            {"categories": ["beauty"]},
            {"add": ["bag"]},
            {"categories": ["beauty", "bag"]},
        ),
    ],
)
def test_뷰티를_더하고_빼면_그_안의_종류도_함께_바뀐다(
    before: dict[str, Any], change: dict[str, Any], after: dict[str, Any]
) -> None:
    made = Change.model_validate(
        {do: {"categories": shelves} for do, shelves in change.items()}
    )
    assert apply(
        SearchConditions.model_validate(before), made
    ) == SearchConditions.model_validate(after)


def test_뷰티에서_틴트를_찾으면_틴트만_본다() -> None:
    made = apply(
        SearchConditions(categories=(Shelf.BEAUTY,)),
        Change.model_validate({"add": {"kinds": ["tint"]}}),
    )
    assert made == SearchConditions.model_validate({"kinds": ["tint"]})
