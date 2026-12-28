"""홈과 코디에 쓰는 트렌드(#124). 판정은 표에 직접 넣는다. 실제 검색량이 아니다."""

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session
from test_cart import member
from test_compose import compose, ids, put
from test_home import batch, buy, join, look, names, tab, wish
from test_preference import change
from test_ranking import people

from app.catalog.models import ProductSize
from app.contract import ColorName
from app.outfit.compose import PARTS, TREND_WEIGHT, load_items
from app.reco import ranking
from app.reco.log import record
from app.reco.models import ActionKind
from app.trend import related
from app.trend.keywords import Keyword
from app.trend.models import Trend, TrendType

Me = tuple[TestClient, UUID]
JUDGED = datetime(2026, 12, 24, 6, tzinfo=UTC)
LEATHER = Keyword(name="가죽 재킷", words=("가죽자켓",), products=("레더 블루종",))
COAT = Keyword(name="롱코트", words=("롱코트",))
LIP = Keyword(name="로즈 립", words=("장미립",))


@pytest.fixture(autouse=True)
def shop(session: Session, monkeypatch: pytest.MonkeyPatch) -> dict[str, UUID]:
    """인기는 바지와 셔츠에 있다. 유행에 걸리는 상품은 아무도 보지 않았다."""
    monkeypatch.setattr(related, "load", lambda: [LEATHER, COAT, LIP])
    made = {
        name: put(session, part, name=name, created_at=datetime(2026, 12, day, 9))
        for day, (part, name) in enumerate(
            [
                ("outer", "레더 블랙 블루종"),
                ("outer", "가죽 갈색 재킷"),
                ("outer", "회색 롱코트"),
                ("lip", "로즈 매트 립"),
                ("outer", "패딩"),
                ("top", "셔츠"),
                ("bottom", "바지"),
                ("lip", "빨간 립"),
            ],
            start=1,
        )
    }
    for fan, liked in zip(
        people(session, 3), (["바지", "셔츠", "빨간 립"], ["바지", "셔츠"], ["바지"])
    ):
        for name in liked:
            record(session, fan, ActionKind.PURCHASE, made[name])
    ranking.rebuild(session)
    return made


def judge(
    session: Session, keyword: str, kind: TrendType = TrendType.STEADY, score: int = 80
) -> None:
    session.merge(
        Trend(
            keyword=keyword,
            type=kind,
            score=score,
            reason="시험",
            year_on_year=50,
            week=date(2026, 12, 14),
            judged_at=JUDGED,
        )
    )
    session.commit()


def tagged(items: list[dict[str, Any]]) -> list[tuple[str, str | None]]:
    """상품 이름과 어느 유행 키워드 때문인지."""
    return [((i.get("product") or i)["name"], i["trend"]) for i in items]


def test_위쪽은_유행하는_상품이_먼저고_누가_봐도_같다(
    client: TestClient, session: Session, shop: dict[str, UUID]
) -> None:
    before = look(client)["popular"]
    assert tagged(before["items"]) == [
        ("바지", None),
        ("셔츠", None),
        ("빨간 립", None),
    ]
    assert before["judged_at"] is None
    judge(session, "가죽 재킷")
    new, fan = join(session, "a"), join(session, "b")
    # 유행하는 상품을 샀거나 찜한 사람도 위쪽은 같다
    buy(session, fan[1], shop["레더 블랙 블루종"])
    wish(fan[0], shop["가죽 갈색 재킷"])
    batch(session)

    top = look(client)["popular"]

    assert tagged(top["items"]) == [
        ("가죽 갈색 재킷", "가죽 재킷"),
        ("레더 블랙 블루종", "가죽 재킷"),
        *tagged(before["items"]),
    ]
    assert datetime.fromisoformat(top["judged_at"]) == JUDGED
    assert tab(fan[0])["personal"] and not tab(new[0])["personal"]
    assert look(new[0])["popular"] == look(fan[0])["popular"] == top


def test_기록이_없으면_탭마다_유행하는_상품이_먼저_나온다(
    client: TestClient, session: Session, shop: dict[str, UUID]
) -> None:
    plain = {name: names(tab(client, name)["items"]) for name in ("clothes", "makeup")}
    judge(session, "가죽 재킷", TrendType.FLASH, 90)
    judge(session, "롱코트", score=70)
    judge(session, "로즈 립", score=80)
    new, _ = join(session, "a")

    # 점수가 높은 키워드부터 하나씩 번갈아 놓는다
    first = {
        "clothes": [
            ("가죽 갈색 재킷", "가죽 재킷"),
            ("회색 롱코트", "롱코트"),
            ("레더 블랙 블루종", "가죽 재킷"),
        ],
        "makeup": [("로즈 매트 립", "로즈 립")],
    }
    for name, ahead in first.items():
        found = tab(client, name)
        moved = [product for product, _ in ahead]
        rest = [(product, None) for product in plain[name] if product not in moved]
        assert tagged(found["items"]) == ahead + rest
        assert not found["personal"]
        assert all(item["reasons"] == [] for item in found["items"])
        assert tab(new, name) == found


@pytest.mark.parametrize("kind", [TrendType.SEASON, TrendType.NONE])
def test_시즌과_유행이_아닌_키워드는_홈과_코디를_바꾸지_않는다(
    client: TestClient, session: Session, kind: TrendType
) -> None:
    before = look(client), compose(client).json(), load_items(session, None, PARTS)
    judge(session, "가죽 재킷", kind, 100)

    assert (
        look(client),
        compose(client).json(),
        load_items(session, None, PARTS),
    ) == before
    judge(session, "가죽 재킷", TrendType.STEADY)
    assert look(client) != before[0]


def test_관련_상품이_없는_유행은_홈과_코디를_바꾸지_않는다(
    client: TestClient, session: Session
) -> None:
    before = look(client), compose(client).json()
    judge(session, "없는 말", score=100)

    assert (look(client), compose(client).json()) == before


def test_품절된_상품은_앞에_놓지_않고_가격이_없는_상품은_뒤에_놓는다(
    client: TestClient, session: Session, shop: dict[str, UUID]
) -> None:
    before = look(client)
    judge(session, "롱코트")
    coat = shop["회색 롱코트"]
    session.execute(
        update(ProductSize).where(ProductSize.product_id == coat).values(stock=0)
    )
    session.commit()

    # 관련 상품이 모두 품절이면 지금까지의 랭킹 순서다
    sold_out = look(client)
    assert sold_out["popular"] == before["popular"]
    for now, old in zip(sold_out["tabs"], before["tabs"], strict=True):
        assert tagged(now["items"]) == tagged(old["items"])

    # 가격 정보가 없는 실제 상품에는 사이즈도 없다
    unpriced = put(session, "outer", name="가격 없는 롱코트", price=None)
    session.execute(delete(ProductSize).where(ProductSize.product_id == unpriced))
    session.commit()
    put(session, "outer", name="검은 롱코트", created_at=datetime(2026, 11, 1))
    ahead = [("검은 롱코트", "롱코트"), ("가격 없는 롱코트", "롱코트")]
    assert tagged(look(client)["popular"]["items"])[:3] == [*ahead, ("바지", None)]
    assert tagged(tab(client)["items"])[:3] == [*ahead, ("바지", None)]
    # 코디에는 살 수 있는 것만 들어간다
    outers = {
        item["name"]
        for made in compose(client).json()
        for item in made["items"]
        if item["trend"]
    }
    assert outers == {"검은 롱코트"}


def test_두_키워드에_걸리면_한_번만_나오고_점수가_높은_쪽을_말한다(
    client: TestClient, session: Session
) -> None:
    put(session, "outer", name="가죽 재킷 롱코트")
    judge(session, "가죽 재킷", score=60)
    judge(session, "롱코트", score=70)

    for items in (look(client)["popular"]["items"], tab(client)["items"]):
        found = tagged(items)
        assert found[0] == ("가죽 재킷 롱코트", "롱코트")
        assert len({name for name, _ in found}) == len(found)

    # 한쪽이 시즌이면 점수가 높아도 유행하는 쪽을 말한다
    judge(session, "롱코트", TrendType.SEASON, 100)
    found = tagged(look(client)["popular"]["items"])
    assert dict(found)["가죽 재킷 롱코트"] == "가죽 재킷"


def test_이미_샀거나_찜한_유행_상품은_나를_위한_추천에서_빠진다(
    session: Session, shop: dict[str, UUID]
) -> None:
    judge(session, "가죽 재킷")
    browser, user = join(session, "a")
    buy(session, user, shop["레더 블랙 블루종"])
    session.commit()

    # 배치가 아직 돌지 않아 기록이 없는 사람과 같은 홈이다
    found = tab(browser)
    assert not found["personal"]
    assert "레더 블랙 블루종" not in names(found["items"])
    assert tagged(found["items"])[0] == ("가죽 갈색 재킷", "가죽 재킷")

    wish(browser, shop["가죽 갈색 재킷"])
    assert all(keyword is None for _, keyword in tagged(tab(browser)["items"]))
    assert "레더 블랙 블루종" in names(look(browser)["popular"]["items"])


def test_내_기록으로_만든_추천은_유행이_바꾸지_않는다(
    session: Session, shop: dict[str, UUID]
) -> None:
    browser, user = join(session, "a")
    change(session, user, None, shop["패딩"])
    batch(session)
    before = look(browser)["tabs"]
    assert before[0]["personal"]

    judge(session, "가죽 재킷")
    change(session, user, None, shop["패딩"])
    batch(session)

    after = look(browser)["tabs"]
    assert [tagged(t["items"]) for t in after] == [tagged(t["items"]) for t in before]


def test_기록은_있는데_추천할_것이_없어_채울_때는_유행이라고_하지_않는다(
    session: Session, shop: dict[str, UUID]
) -> None:
    judge(session, "로즈 립")
    browser, user = join(session, "a")
    buy(session, user, shop["로즈 매트 립"], shop["빨간 립"])
    batch(session)
    put(session, "lip", name="새 로즈 립")

    found = tab(browser, "makeup")
    assert found["personal"]
    assert tagged(found["items"]) == [("새 로즈 립", None)]


def test_홈과_트렌드_화면은_같은_관련_상품을_보인다(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.trend.router.load", lambda: [LEATHER, COAT, LIP])
    judge(session, "가죽 재킷")

    [trend] = client.get("/api/trends").json()["items"]

    at_home = [n for n, k in tagged(look(client)["popular"]["items"]) if k]
    assert at_home == names(trend["products"])


def test_코디에서_유행하는_상품이_트렌드_점수만큼_더_높은_점수를_받는다(
    session: Session, shop: dict[str, UUID]
) -> None:
    def tastes() -> dict[UUID, float]:
        return {item.id: item.taste for item, _ in load_items(session, None, PARTS)}

    before = tastes()
    judge(session, "가죽 재킷", score=100)
    judge(session, "롱코트", score=50)

    more = {
        name: round(tastes()[product_id] - before[product_id], 9)
        for name, product_id in shop.items()
    }
    assert more == {
        name: {
            "레더 블랙 블루종": TREND_WEIGHT,
            "가죽 갈색 재킷": TREND_WEIGHT,
            "회색 롱코트": TREND_WEIGHT / 2,
        }.get(name, 0)
        for name in shop
    }


def test_유행하는_상품이_든_코디가_먼저_나오고_키워드가_보인다(
    client: TestClient, session: Session, shop: dict[str, UUID]
) -> None:
    pants = shop["바지"]
    plain = put(session, "outer", name="싼 점퍼", price=1_000)
    assert str(plain) in ids(compose(client, pants).json()[0])  # 점수가 같으면 싼 것
    judge(session, "롱코트")

    [first, *_] = compose(client, pants).json()
    said = {item["name"]: item["trend"] for item in first["items"]}
    assert said["회색 롱코트"] == "롱코트"
    assert [name for name, keyword in said.items() if keyword] == ["회색 롱코트"]

    # 고정한 상품은 유행이라서 고른 것이 아니다
    for made in compose(client, shop["회색 롱코트"]).json():
        assert all(item["trend"] is None for item in made["items"])
    # 예산은 유행보다 먼저다
    cheap = compose(client, pants, budget=35_000).json()
    assert cheap and all(made["total"] <= 35_000 for made in cheap)
    assert str(plain) in ids(cheap[0])


def test_색이_부딪히거나_더_인기_있으면_유행이라도_먼저_나오지_않는다(
    session: Session, shop: dict[str, UUID]
) -> None:
    browser = member("a@example.com")
    clash = put(session, "outer", ColorName.YELLOW, name="노란 롱코트")
    red = put(session, "bottom", ColorName.RED, name="빨간 치마")
    session.execute(
        delete(ProductSize).where(ProductSize.product_id == shop["회색 롱코트"])
    )
    session.commit()
    judge(session, "롱코트", score=100)
    assert str(clash) not in ids(compose(browser, red).json()[0])

    # 셔츠는 이미 인기 있다. 아무도 보지 않은 유행 상품이 인기를 뒤집지 않는다
    top = put(session, "top", name="롱코트 모양 상의", price=1_000)
    assert str(top) not in ids(compose(browser, shop["바지"]).json()[0])


def test_판정이_하나도_없으면_목록을_읽지_않는다(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail() -> list[Keyword]:
        raise AssertionError("읽지 않아야 한다")

    monkeypatch.setattr(related, "load", fail)
    assert session.scalars(select(Trend)).all() == []
    assert look(client)["popular"]["judged_at"] is None
    assert compose(client).status_code == 200
