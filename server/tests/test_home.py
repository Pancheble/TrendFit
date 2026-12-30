"""개인화 홈과 기억한 취향. 행동을 쌓고, 배치를 돌리고, API로 홈과 기억을 본다."""

import json
import subprocess
import sys
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, tzinfo
from decimal import Decimal
from threading import Event
from typing import Any, Self
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.orm import Session
from test_measurements import agree, member
from test_preference import attributes, change
from test_products import product
from test_ranking import people

from app.catalog.models import Product, ProductSize
from app.contract import ProductKind
from app.db import get_engine
from app.outfit.models import Outfit, OutfitSave
from app.reco import home, llm, ranking
from app.reco.jacket import jackets
from app.reco.log import Slot, record, record_purchase
from app.reco.models import Action, ActionKind, Home, HomeOrder
from app.shop.models import User
from experiments import llm_order

BLACK, NAVY, TWIN, KHAKI, COAT, ROSE, PINK, RED, CREAM, GONE = (
    UUID(int=n) for n in range(201, 211)
)
WISH, VIEW = ActionKind.WISH, ActionKind.VIEW
Tab = dict[str, Any]


@pytest.fixture(autouse=True)
def catalog(session: Session) -> None:
    """인기는 검은 바지와 빨간 립에 있다. '남색 바지 2'는 '남색 바지'와 속성이 같다."""
    for day, (product_id, name, found) in enumerate(
        [
            (CREAM, "크림", attributes("skincare", "white")),
            (PINK, "분홍 립 2", attributes("lip", "pink")),
            (ROSE, "분홍 립", attributes("lip", "pink")),
            (RED, "빨간 립", attributes("lip", "red")),
            (COAT, "남색 코트", attributes("outer", "navy", fit="regular")),
            (TWIN, "남색 바지 2", attributes("bottom", "navy", fit="slim")),
            (NAVY, "남색 바지", attributes("bottom", "navy", fit="slim")),
            (KHAKI, "카키 바지", attributes("bottom", "khaki", fit="regular")),
            (BLACK, "검은 바지", attributes("bottom", "black", fit="oversized")),
            (GONE, "품절 바지", attributes("bottom", "navy", fit="slim")),
        ],
        start=1,
    ):
        session.add(
            product(
                id=product_id,
                name=name,
                attributes=found,
                created_at=datetime(2026, 12, day, tzinfo=UTC),
                sizes=[ProductSize(size="F", position=0, stock=product_id != GONE)],
            )
        )
    session.commit()
    for fan in people(session, 3):
        record(session, fan, ActionKind.PURCHASE, BLACK)
        record(session, fan, ActionKind.PURCHASE, RED)
    ranking.rebuild(session)


def join(session: Session, name: str) -> tuple[TestClient, UUID]:
    email = f"{name}@example.com"
    browser = member(email)
    return browser, session.scalars(select(User.id).where(User.email == email)).one()


@pytest.fixture
def a(session: Session) -> tuple[TestClient, UUID]:
    return join(session, "a")


@pytest.fixture
def b(session: Session) -> tuple[TestClient, UUID]:
    return join(session, "b")


def batch(session: Session, as_of: datetime | None = None) -> int:
    session.commit()
    return home.rebuild(session, as_of)


def db_now(session: Session) -> datetime:
    """배치가 행동의 시각과 견주는 DB의 시계."""
    return session.scalars(select(func.now())).one()


def look(browser: TestClient) -> dict[str, Any]:
    response = browser.get("/api/home")
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


def tab(browser: TestClient, name: str = "clothes") -> Tab:
    found: Tab = next(t for t in look(browser)["tabs"] if t["tab"] == name)
    return found


def names(items: Iterable[dict[str, Any]]) -> list[str]:
    return [(item.get("product") or item)["name"] for item in items]


def bottoms(found: Tab) -> list[str]:
    """바지끼리의 순서."""
    return [name for name in names(found["items"]) if "바지" in name]


def reasons(found: Tab, name: str) -> list[dict[str, Any]]:
    item = next(i for i in found["items"] if i["product"]["name"] == name)
    given: list[dict[str, Any]] = item["reasons"]
    return given


def memory(browser: TestClient) -> dict[str, Any]:
    response = browser.get("/api/me/memory")
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


def buy(session: Session, user: UUID, *bought: UUID) -> UUID:
    order = uuid4()
    record_purchase(session, user, order, [(p, "F", 1) for p in bought])
    return order


def wish(browser: TestClient, *products: UUID) -> None:
    for product_id in products:
        assert browser.put(f"/api/me/wishlist/{product_id}").status_code == 204


def save_outfit(session: Session, *users: UUID) -> None:
    session.add(Outfit(id=UUID(int=300), name="코디", position=0))
    session.flush()
    session.add_all(OutfitSave(user_id=u, outfit_id=UUID(int=300)) for u in users)


def test_같은_코디를_저장해도_다르게_행동하면_아래쪽만_달라진다(
    session: Session, a: tuple[TestClient, UUID], b: tuple[TestClient, UUID]
) -> None:
    save_outfit(session, a[1], b[1])
    batch(session)
    assert look(a[0])["tabs"] == look(b[0])["tabs"]

    for _ in range(3):
        change(session, a[1], BLACK, NAVY)
        change(session, b[1], NAVY, KHAKI)
    assert batch(session) >= 2

    mine, other = tab(a[0]), tab(b[0])

    assert mine["personal"] and other["personal"]
    assert bottoms(mine)[:2] == ["남색 바지", "남색 바지 2"]
    assert bottoms(other)[0] == "카키 바지"
    # 위쪽은 모두에게 같고 랭킹 순서다
    assert look(a[0])["popular"] == look(b[0])["popular"]
    assert set(names(look(a[0])["popular"]["items"])) == {"검은 바지", "빨간 립"}


def test_근거가_있는_칸이_먼저_나온다(
    session: Session, a: tuple[TestClient, UUID]
) -> None:
    change(session, a[1], None, COAT, Slot.OUTER)
    batch(session)

    # 바지가 더 인기 있어도 기록이 없는 칸이 앞자리를 차지하지 않는다
    found = tab(a[0])
    assert names(found["items"])[:2] == ["남색 코트", "검은 바지"]
    assert [r["after"] for r in reasons(found, "남색 코트")] == ["남색 코트"]


def test_옷_탭은_옷만_메이크업_탭은_화장품만_나온다(
    client: TestClient, session: Session, a: tuple[TestClient, UUID]
) -> None:
    change(session, a[1], None, NAVY)
    change(session, a[1], None, ROSE, Slot.LIP)
    change(session, a[1], None, "bob", Slot.HAIR)
    batch(session)

    for browser in (a[0], client):  # 내 추천과 모두에게 같은 인기순
        assert [t["tab"] for t in look(browser)["tabs"]] == ["clothes", "makeup"]
        clothes, makeup = tab(browser), tab(browser, "makeup")
        assert {i["product"]["attributes"]["category"] for i in clothes["items"]} == {
            "bottom",
            "outer",
        }
        assert set(names(makeup["items"])) == {"분홍 립", "분홍 립 2", "빨간 립"}


def test_기록이_없거나_로그인하지_않으면_모두_같은_인기순이다(
    client: TestClient, session: Session, a: tuple[TestClient, UUID]
) -> None:
    batch(session)

    assert look(a[0]) == look(client)
    clothes = tab(client)
    assert not clothes["personal"]
    assert names(clothes["items"])[0] == "검은 바지"
    assert names(tab(client, "makeup")["items"])[0] == "빨간 립"
    assert all(item["reasons"] == [] for item in clothes["items"])
    assert clothes["computed_at"] == look(client)["popular"]["ranked_at"] is not None


def test_근거는_그_상품의_순위를_올린_행동이다(
    session: Session, a: tuple[TestClient, UUID]
) -> None:
    record(session, a[1], WISH, NAVY)
    swap = change(session, a[1], BLACK, TWIN)
    record(session, a[1], WISH, ROSE)
    batch(session)

    clothes = tab(a[0])

    wished = {
        "source": f"product:{NAVY}",
        "kind": "wish",
        "slot": "bottom",
        "after": "남색 바지",
        "before": None,
        "attributes": ["color", "fit"],
    }
    swapped = {
        "source": f"swap:{swap}",
        "kind": "swap",
        "slot": "bottom",
        "after": "남색 바지 2",
        "before": "검은 바지",
        "attributes": ["color", "fit"],
    }
    given = reasons(clothes, "남색 바지 2")
    assert sorted(given, key=lambda r: r["kind"]) == [swapped, wished]
    # 립을 찜한 것은 옷의 근거가 아니고, 닮은 데가 없는 상품에는 근거가 없다
    assert reasons(clothes, "검은 바지") == reasons(clothes, "카키 바지") == []
    assert [r["source"] for r in reasons(tab(a[0], "makeup"), "분홍 립 2")] == [
        f"product:{ROSE}"
    ]


def test_지운_근거는_다음_추천부터_빠지고_되돌리면_돌아온다(
    session: Session, a: tuple[TestClient, UUID]
) -> None:
    now = db_now(session)
    for _ in range(3):
        change(session, a[1], BLACK, KHAKI)
    batch(session, now)
    without = tab(a[0])["items"]
    record(session, a[1], ActionKind.PURCHASE, COAT)  # 홈을 다시 만들게만 한다
    wish = f"product:{NAVY}"
    for _ in range(4):
        change(session, a[1], KHAKI, NAVY)
    record(session, a[1], WISH, NAVY)
    batch(session, now)
    before = tab(a[0])["items"]
    assert names(before) != names(without)
    url = f"/api/me/memory/{wish}"

    assert a[0].delete(url).status_code == 204
    assert a[0].delete(url).status_code == 204  # 두 번 눌러도 같다
    assert wish not in {r["source"] for r in memory(a[0])["remembered"]}
    assert tab(a[0])["items"] == before  # 화면의 추천은 다음 배치에서 바뀐다
    batch(session, now)
    gone = tab(a[0])["items"]
    assert wish not in {r["source"] for item in gone for r in item["reasons"]}
    assert gone != before

    assert a[0].put(url).status_code == 204
    assert a[0].put(url).status_code == 204
    assert wish in {r["source"] for r in memory(a[0])["remembered"]}
    batch(session, now)
    assert tab(a[0])["items"] == before


def test_근거를_모두_지우면_인기순으로_돌아가고_다시_한_행동은_센다(
    client: TestClient, session: Session, a: tuple[TestClient, UUID]
) -> None:
    record(session, a[1], WISH, NAVY)
    batch(session)
    assert tab(a[0])["personal"]

    for item in memory(a[0])["remembered"]:
        assert a[0].delete(f"/api/me/memory/{item['source']}").status_code == 204
    batch(session)
    assert look(a[0]) == look(client)
    assert memory(a[0])["remembered"] == []

    # 찜을 풀었다가 다시 하면 지운 뒤의 새 행동이다
    record(session, a[1], ActionKind.UNWISH, NAVY)
    record(session, a[1], WISH, NAVY)
    batch(session)
    assert [r["kind"] for r in memory(a[0])["remembered"]] == ["wish"]
    assert reasons(tab(a[0]), "남색 바지 2")


def test_기억은_고른_것과_버린_것을_말하고_최근_것부터_나온다(
    session: Session, a: tuple[TestClient, UUID]
) -> None:
    record(session, a[1], VIEW, ROSE)
    session.commit()
    change(session, a[1], BLACK, NAVY)
    session.commit()
    change(session, a[1], "long_wave", "bob", Slot.HAIR)
    session.commit()

    hair, swap, view = memory(a[0])["remembered"]

    assert (hair["slot"], hair["before"], hair["after"]) == ("hair", "long_wave", "bob")
    assert (swap["before"], swap["after"]) == ("검은 바지", "남색 바지")
    assert swap["chosen"] == [
        {"attribute": "color", "value": "navy"},
        {"attribute": "fit", "value": "slim"},
    ]
    assert swap["dropped"] == [
        {"attribute": "color", "value": "black"},
        {"attribute": "fit", "value": "oversized"},
    ]
    assert (view["kind"], view["after"], view["dropped"]) == ("view", "분홍 립", [])


def test_산_상품은_빠지고_비슷한_옷은_내려간다(
    session: Session, a: tuple[TestClient, UUID], b: tuple[TestClient, UUID]
) -> None:
    # b는 같은 취향을 배우지만 산 것은 아니다
    order = buy(session, a[1], NAVY, ROSE)
    for _ in range(2):  # 비슷하다고 깎였다면 빨간 립에 밀릴 만큼만 분홍을 고른다
        change(session, a[1], None, ROSE, Slot.LIP)
    change(session, b[1], None, NAVY)
    batch(session)

    mine, other = names(tab(a[0])["items"]), names(tab(b[0])["items"])

    assert "남색 바지" not in mine
    assert mine[-1] == "남색 바지 2"
    assert other.index("남색 바지 2") < other.index("카키 바지")
    # 화장품은 비슷한 것을 다시 사니 깎지 않는다
    assert names(tab(a[0], "makeup")["items"]) == ["분홍 립 2", "빨간 립"]
    # 주문을 취소하면 다시 나온다
    record_purchase(session, a[1], order, [(NAVY, "F", 1)], ActionKind.PURCHASE_CANCEL)
    batch(session)
    assert "남색 바지" in names(tab(a[0])["items"])


def test_찜한_상품은_빠지고_비슷한_것이_나오고_찜을_풀면_돌아온다(
    session: Session, a: tuple[TestClient, UUID], b: tuple[TestClient, UUID]
) -> None:
    wish(a[0], NAVY, ROSE)
    wish(b[0], KHAKI)
    batch(session)

    clothes = tab(a[0])
    # 다른 사람이 찜한 카키 바지는 그대로 나온다
    assert bottoms(clothes) == ["검은 바지", "남색 바지 2", "카키 바지"]
    assert [r["after"] for r in reasons(clothes, "남색 바지 2")] == ["남색 바지"]
    assert set(names(tab(a[0], "makeup")["items"])) == {"분홍 립 2", "빨간 립"}

    # 배운 취향을 지워도 찜한 것은 그대로다
    assert a[0].delete(f"/api/me/memory/product:{NAVY}").status_code == 204
    batch(session)
    assert "남색 바지" not in names(tab(a[0])["items"])

    assert a[0].delete(f"/api/me/wishlist/{NAVY}").status_code == 204
    batch(session)
    assert "남색 바지" in names(tab(a[0])["items"])


def test_한_종류를_모두_사면_다시_추천하지_않고_남은_것이_생기면_보인다(
    client: TestClient,
    session: Session,
    a: tuple[TestClient, UUID],
    b: tuple[TestClient, UUID],
) -> None:
    order = buy(session, a[1], ROSE, PINK, RED)
    batch(session)

    makeup = tab(a[0], "makeup")
    assert makeup["items"] == []
    assert makeup["personal"]  # 기록이 없어서 빈 것이 아니다
    # 한 사람이 산 것이 다른 사람의 추천에서 빠지지는 않는다
    everyone = {"분홍 립", "분홍 립 2", "빨간 립"}
    for other in (b[0], client):
        assert set(names(tab(other, "makeup")["items"])) == everyone

    session.add(
        product(
            id=UUID(int=211),
            name="새 립",
            attributes=attributes("lip", "red"),
            sizes=[ProductSize(size="F", position=0, stock=1)],
        )
    )
    session.commit()
    assert names(tab(a[0], "makeup")["items"]) == ["새 립"]
    record(session, a[1], WISH, COAT)  # 홈을 다시 만들게만 한다
    batch(session)
    assert names(tab(a[0], "makeup")["items"]) == ["새 립"]

    record_purchase(session, a[1], order, [(ROSE, "F", 1)], ActionKind.PURCHASE_CANCEL)
    batch(session)
    assert set(names(tab(a[0], "makeup")["items"])) == {"분홍 립", "새 립"}


def test_찜한_채로_근거를_모두_지워도_찜한_상품은_나오지_않는다(
    client: TestClient, session: Session, a: tuple[TestClient, UUID]
) -> None:
    wish(a[0], NAVY)
    batch(session)
    assert a[0].delete(f"/api/me/memory/product:{NAVY}").status_code == 204
    batch(session)

    assert names(a[0].get("/api/me/wishlist").json()) == ["남색 바지"]
    clothes = tab(a[0])
    assert not clothes["personal"]
    shared = names(tab(client)["items"])
    assert "남색 바지" in shared
    assert names(clothes["items"]) == [n for n in shared if n != "남색 바지"]

    assert a[0].delete(f"/api/me/wishlist/{NAVY}").status_code == 204
    assert names(tab(a[0])["items"]) == shared


def test_가진_상품에서_빼면_다시_추천하고_되돌릴_수_있다(
    session: Session, a: tuple[TestClient, UUID]
) -> None:
    buy(session, a[1], NAVY)
    session.commit()
    buy(session, a[1], ROSE)
    batch(session)
    assert names(memory(a[0])["owned"]) == ["분홍 립", "남색 바지"]
    url = f"/api/me/memory/owned:{NAVY}"

    assert a[0].delete(url).status_code == 204
    assert names(memory(a[0])["owned"]) == ["분홍 립"]
    # 가진 상품에서 빼도 산 것에서 배운 취향은 남는다. 그것은 따로 지운다
    assert f"product:{NAVY}" in {r["source"] for r in memory(a[0])["remembered"]}
    batch(session)
    assert "남색 바지" in names(tab(a[0])["items"])

    assert a[0].put(url).status_code == 204
    batch(session)
    assert "남색 바지" not in names(tab(a[0])["items"])

    a[0].delete(url)
    buy(session, a[1], NAVY)  # 뺀 뒤에 다시 샀다
    session.commit()
    assert "남색 바지" in names(memory(a[0])["owned"])


def test_남의_근거와_없는_근거는_지울_수_없다(
    client: TestClient,
    session: Session,
    a: tuple[TestClient, UUID],
    b: tuple[TestClient, UUID],
) -> None:
    record(session, a[1], WISH, NAVY)
    buy(session, a[1], ROSE)
    batch(session)
    kept = memory(a[0])

    for source in (f"product:{NAVY}", f"owned:{ROSE}", "product:x", "아무거나"):
        assert b[0].delete(f"/api/me/memory/{source}").status_code == 404
        assert b[0].put(f"/api/me/memory/{source}").status_code == 404
        assert client.delete(f"/api/me/memory/{source}").status_code == 401
    assert client.get("/api/me/memory").status_code == 401
    assert memory(b[0]) == {"remembered": [], "owned": []}
    assert memory(a[0]) == kept


def test_저장과_찜과_구매가_있던_사람의_홈만_다시_만든다(
    session: Session, a: tuple[TestClient, UUID], b: tuple[TestClient, UUID]
) -> None:
    start = datetime.now(UTC) + timedelta(hours=1)
    batch(session, start)  # 견본을 산 팬들의 홈을 먼저 만들어 둔다

    record(session, a[1], VIEW, NAVY)
    record(session, a[1], ActionKind.CART_ADD, NAVY, size="F", quantity=1)
    assert batch(session, start) == 0
    assert not tab(a[0])["personal"]

    save_outfit(session, a[1])
    record(session, b[1], WISH, NAVY)
    assert batch(session, start) == 2
    assert tab(a[0])["personal"] and tab(b[0])["personal"]

    assert batch(session, start + timedelta(hours=1)) == 0  # 그 뒤로 한 일이 없다
    assert datetime.fromisoformat(tab(a[0])["computed_at"]) == start


def test_쓸_기록이_없는_사람도_새_행동이_없으면_다시_처리하지_않는다(
    session: Session, a: tuple[TestClient, UUID]
) -> None:
    start = datetime.now(UTC) + timedelta(hours=1)
    batch(session, start)
    save_outfit(session, a[1])  # 코디 저장만으로는 취향을 배우지 않는다

    assert batch(session, start) == 1
    assert not tab(a[0])["personal"]
    assert batch(session, start + timedelta(hours=1)) == 0

    session.add(
        Action(
            user_id=a[1],
            kind=WISH,
            product_id=NAVY,
            detail={},
            created_at=start + timedelta(hours=2),
        )
    )
    assert batch(session, start + timedelta(hours=3)) == 1
    assert tab(a[0])["personal"]


def test_배치가_도는_동안_지운_근거도_다음_배치가_반영한다(
    session: Session, a: tuple[TestClient, UUID]
) -> None:
    now = datetime.now(UTC) + timedelta(hours=1)
    record(session, a[1], WISH, NAVY)
    batch(session, now)
    waiting = text("SELECT count(*) FROM pg_locks WHERE NOT granted")

    with ThreadPoolExecutor(1) as pool:
        # 배치가 홈을 새로 넣고 아직 commit하지 않은 순간이다
        session.execute(text("LOCK TABLE homes IN EXCLUSIVE MODE"))
        session.execute(delete(Home).where(Home.user_id == a[1]))
        session.add(Home(user_id=a[1], computed_at=now))
        session.flush()
        forgot = pool.submit(a[0].delete, f"/api/me/memory/product:{NAVY}")
        deadline = datetime.now(UTC) + timedelta(seconds=10)
        while session.scalar(waiting) != 1 and datetime.now(UTC) < deadline:
            pass
        assert session.scalar(waiting) == 1
        session.commit()
        assert forgot.result().status_code == 204

    assert batch(session, now) == 1
    assert not tab(a[0])["personal"]


@pytest.fixture
def app_clock(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> timedelta:
    """배치가 보는 앱의 시계를 DB의 시계보다 이만큼 앞당긴다. 음수면 늦춘다."""
    ahead: timedelta = request.param

    class Shifted(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> Self:
            return super().now(tz) + ahead

    monkeypatch.setattr(home, "datetime", Shifted)
    return ahead


both_ways = pytest.mark.parametrize(
    "app_clock",
    [timedelta(minutes=2), timedelta(minutes=-2)],
    ids=["db-late", "db-fast"],
    indirect=True,
)


def wished_before(session: Session, *users: UUID) -> None:
    """겹쳐 보는 1분보다 먼저 카키 바지를 찜했다."""
    session.add_all(
        Action(
            user_id=user,
            kind=WISH,
            product_id=KHAKI,
            detail={},
            created_at=func.now() - timedelta(seconds=90),
        )
        for user in users
    )


@both_ways
def test_DB와_앱의_시계가_어긋나도_홈을_만든_뒤의_찜과_구매를_반영한다(
    session: Session,
    a: tuple[TestClient, UUID],
    b: tuple[TestClient, UUID],
    app_clock: timedelta,
) -> None:
    wished_before(session, a[1], b[1])
    batch(session)
    for browser, _ in (a, b):
        assert "남색 바지" in names(tab(browser)["items"])

    wish(a[0], NAVY)
    buy(session, b[1], NAVY)
    batch(session)

    for browser, _ in (a, b):
        assert "남색 바지" not in names(tab(browser)["items"])


@both_ways
def test_DB와_앱의_시계가_어긋나도_새_행동이_없으면_다시_만들지_않는다(
    session: Session, a: tuple[TestClient, UUID], app_clock: timedelta
) -> None:
    wished_before(session, a[1])
    batch(session)
    made_at = tab(a[0])["computed_at"]

    batch(session)

    assert tab(a[0])["personal"]
    assert tab(a[0])["computed_at"] == made_at


@both_ways
def test_홈을_만드는_동안_한_행동도_다음_배치가_반영한다(
    session: Session,
    a: tuple[TestClient, UUID],
    b: tuple[TestClient, UUID],
    app_clock: timedelta,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wished_before(session, a[1], b[1])

    def wish_meanwhile(*given: Any) -> Any:
        """배치가 행동을 다 읽은 뒤에 b가 찜한다."""
        wish(b[0], NAVY)
        return jackets(*given)

    with Session(get_engine()) as slow, monkeypatch.context() as patched:
        patched.setattr(home, "jackets", wish_meanwhile)
        # a의 구매는 배치보다 먼저 시작했지만 배치가 끝난 뒤에 commit된다
        buy(slow, a[1], NAVY)
        batch(session)
        slow.commit()
    for browser, _ in (a, b):
        assert "남색 바지" in names(tab(browser)["items"])

    batch(session)

    for browser, _ in (a, b):
        assert "남색 바지" not in names(tab(browser)["items"])


def test_품절된_상품은_추천하지_않고_지워진_상품은_빠진다(
    session: Session, a: tuple[TestClient, UUID]
) -> None:
    record(session, a[1], WISH, NAVY)
    record(session, a[1], WISH, GONE)
    batch(session)
    assert "품절 바지" not in names(tab(a[0])["items"])

    session.execute(delete(Product).where(Product.id == NAVY))
    session.commit()

    clothes = tab(a[0])
    assert "남색 바지" not in names(clothes["items"])
    # 이름을 말할 수 없는 근거는 보이지 않는다
    assert [r["after"] for r in reasons(clothes, "남색 바지 2")] == ["품절 바지"]


def test_재고를_모르는_상품은_추천하고_품절로_보지_않는다(session: Session) -> None:
    unknown, gone = uuid4(), uuid4()
    for number, sizes in (
        (unknown, []),
        (gone, [ProductSize(size="F", position=0, stock=0)]),
    ):
        session.add(
            product(id=number, kind=ProductKind.REAL, price=10_000, sizes=sizes)
        )
    session.commit()

    found = {item.id for item in home.catalog(session)}

    assert unknown in found and gone not in found


def test_가격이_없는_상품도_추천하고_점수가_같으면_살_수_있는_것부터_나온다(
    client: TestClient, session: Session, a: tuple[TestClient, UUID]
) -> None:
    session.add(
        product(
            id=UUID(int=1),
            name="가격 없는 바지",
            price=None,
            attributes=attributes("bottom", "navy", fit="slim"),
            created_at=datetime(2026, 12, 20, tzinfo=UTC),
        )
    )
    record(session, a[1], WISH, NAVY)
    batch(session)

    assert bottoms(tab(a[0]))[1:4] == ["남색 바지", "남색 바지 2", "가격 없는 바지"]
    # 인기순도 상품 목록처럼 살 수 없는 상품을 뒤에 둔다
    assert names(tab(client)["items"])[-1] == "가격 없는 바지"


def test_명령_하나가_취향과_홈을_차례로_만든다(
    session: Session, a: tuple[TestClient, UUID]
) -> None:
    record(session, a[1], WISH, NAVY)
    session.commit()

    # 앱을 불러오지 않은 새 프로세스라야 빠진 import가 드러난다
    done = subprocess.run(
        [sys.executable, "-m", "app.reco.home"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0, done.stderr
    assert "취향 갱신" in done.stdout and "홈 갱신" in done.stdout
    assert tab(a[0])["personal"]


def add_cold(session: Session, count: int = 10_000) -> None:
    """아무도 보지 않은 가격 없는 실제 바지를 많이 넣는다."""
    session.execute(
        insert(Product),
        [
            {
                "id": UUID(int=10_000 + n),
                "kind": ProductKind.REAL,
                "name": "새 바지",
                "price": None,
                "attributes": attributes("bottom", "pink", fit="oversized"),
            }
            for n in range(count)
        ],
    )
    session.commit()


def test_기록_없는_상품이_많이_들어와도_기록_있는_상품의_인기는_그대로다(
    session: Session,
) -> None:
    (fan,) = people(session, 1)
    record(session, fan, WISH, NAVY)
    record(session, fan, VIEW, KHAKI)
    ranking.rebuild(session)

    def popular() -> dict[str, float]:
        kept = {KHAKI: "카키", NAVY: "남색", BLACK: "검은", TWIN: "기록 없음"}
        return {kept[i.id]: i.popular for i in home.catalog(session) if i.id in kept}

    before = popular()
    add_cold(session)

    assert popular() == before
    assert before["기록 없음"] == 0 < before["카키"] < before["남색"] < before["검은"]


def test_취향에_맞는_새_상품이_취향과_다르고_한_번_본_상품보다_앞에_온다(
    session: Session, a: tuple[TestClient, UUID], b: tuple[TestClient, UUID]
) -> None:
    add_cold(session)
    record(session, people(session, 1)[0], VIEW, KHAKI)
    ranking.rebuild(session)
    for _ in range(2):  # 근거 2. '남색 바지 2'는 아무도 보지 않았다
        change(session, a[1], None, NAVY)
    record(session, b[1], WISH, COAT)
    batch(session)

    mine = bottoms(tab(a[0]))
    assert mine.index("남색 바지 2") < mine.index("카키 바지")
    # 바지 기록이 없는 사람에게는 랭킹 순서 그대로다
    assert bottoms(tab(b[0]))[:2] == ["검은 바지", "카키 바지"]


# 아래는 LLM이 순서와 이유를 정하는 부분이다. 진짜 모델 자리(llm.ask)만 바꿔 끼운다
Given = dict[str, Any]
Say = Callable[[Given], Any]


@pytest.fixture
def llm_says(monkeypatch: pytest.MonkeyPatch) -> Callable[[Say], list[Given]]:
    """받은 것을 보고 답하는 LLM으로 바꾼다. 물어본 내용이 돌려준 목록에 쌓인다.

    답이 글이 아니면 순서로 보고 JSON으로 만든다.
    """

    def use(say: Say) -> list[Given]:
        asked: list[Given] = []

        def ask(instructions: str, data: str, meter: llm.Meter) -> llm.Reply:
            given = json.loads(data)
            asked.append(given)
            meter.input_tokens, meter.output_tokens = 900, 120
            meter.cost_usd = Decimal("0.0012")
            said = say(given)
            text = said if isinstance(said, str) else json.dumps({"order": said})
            return llm.Reply(text, sample=False)

        monkeypatch.setattr(llm, "ask", ask)
        return asked

    return use


def color(candidate: Given) -> str:
    found: str = candidate["attributes"]["color"][0]
    return found


def khaki_first(given: Given) -> list[Given]:
    """점수와 다른 순서. 카키, 검정, 남색이고 근거는 고르지 않는다."""
    order = ["khaki", "black", "navy", "red", "pink"]
    ranked = sorted(given["candidates"], key=lambda c: order.index(color(c)))
    return [{"candidate": c["number"]} for c in ranked]


def orders(session: Session, user: UUID, name: str = "clothes") -> list[HomeOrder]:
    session.rollback()  # 다른 연결이 쓴 것을 본다
    return list(
        session.scalars(
            select(HomeOrder)
            .where(HomeOrder.user_id == user, HomeOrder.tab == name)
            .order_by(HomeOrder.id)
        )
    )


def test_LLM이_정한_순서로_나오고_점수_순서와_시간과_비용이_남는다(
    session: Session, a: tuple[TestClient, UUID], llm_says: Callable[[Say], list[Given]]
) -> None:
    record(session, a[1], WISH, NAVY)
    batch(session)
    by_score = names(tab(a[0])["items"])
    llm_says(khaki_first)
    record(session, a[1], WISH, NAVY)
    batch(session)

    by_llm = names(tab(a[0])["items"])
    assert by_llm[0] == "카키 바지" != by_score[0]
    assert set(by_llm) == set(by_score)

    said = {str(p.id): p.name for p in session.scalars(select(Product))}
    before, after = orders(session, a[1])
    # 예시의 답은 기록만 하고 화면에는 점수 순서를 쓴다
    assert (before.model, before.shown, before.cost_usd) == (
        "sample-1",
        False,
        Decimal(0),
    )
    assert before.llm_order is not None
    assert after.shown and after.error is None and after.llm_order is not None
    assert [said[i] for i in after.score_order] == by_score
    assert [said[i] for i in after.llm_order] == by_llm
    assert (after.input_tokens, after.output_tokens) == (900, 120)
    assert after.cost_usd == Decimal("0.0012")
    assert after.duration_ms >= 0


def test_후보에_없거나_빠지거나_겹친_답이_와도_후보만_한_번씩_나온다(
    session: Session, a: tuple[TestClient, UUID], llm_says: Callable[[Say], list[Given]]
) -> None:
    record(session, a[1], WISH, NAVY)
    batch(session)
    by_score = names(tab(a[0])["items"])

    def say(given: Given) -> list[Given]:
        found = {color(c): c["number"] for c in given["candidates"]}
        last = found.get("khaki") or found["red"]
        numbers = [999, 0, -1, last, last, len(given["candidates"]) + 1]
        return [{"candidate": n, "evidence": [1, 999, 0, -1]} for n in numbers]

    llm_says(say)
    record(session, a[1], WISH, NAVY)
    batch(session)

    # 답에 있던 카키 바지가 앞에 오고, 빠진 상품은 점수 순서로 채운다
    rest = [name for name in by_score if name != "카키 바지"]
    assert names(tab(a[0])["items"]) == ["카키 바지", *rest]
    assert "품절 바지" not in rest
    assert orders(session, a[1])[-1].shown


@pytest.mark.parametrize(
    "answer",
    [
        "",
        "\x00",
        "남색 바지를 추천해요",
        "null",
        "[1, 2]",
        '{"order": [{"candidate": 1}',
        '{"order": []}',
        '{"order": [{"candidate": 999}]}',
        '{"order": [{"candidate": "남색 바지"}]}',
        '{"order": [{"candidate": 1, "evidence": "찜"}]}',
    ],
)
def test_답의_형식이_틀리면_점수_순서가_나온다(
    session: Session,
    a: tuple[TestClient, UUID],
    llm_says: Callable[[Say], list[Given]],
    answer: str,
) -> None:
    now = db_now(session)
    record(session, a[1], WISH, NAVY)
    batch(session, now)
    by_score = tab(a[0])

    llm_says(lambda given: answer)
    record(session, a[1], WISH, NAVY)
    batch(session, now)

    assert tab(a[0]) == by_score
    run = orders(session, a[1])[-1]
    assert run.error and run.llm_order is None and not run.shown
    assert run.cost_usd == Decimal("0.0012")  # 실패해도 쓴 돈은 남는다


def test_늦거나_실패하면_점수_순서가_나오고_다른_사람은_그대로_만든다(
    session: Session,
    a: tuple[TestClient, UUID],
    b: tuple[TestClient, UUID],
    llm_says: Callable[[Say], list[Given]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = db_now(session)
    late, broken = a, b
    fine = join(session, "c")
    for person, liked in (late, NAVY), (broken, COAT), (fine, KHAKI):
        record(session, person[1], WISH, liked)
    batch(session, now)
    by_score = [tab(person[0]) for person in (late, broken)]
    release = Event()

    def say(given: Given) -> list[Given]:
        liked = {c for e in given["evidence"] for c in e["chosen"]["color"]}
        slots = {e["slot"] for e in given["evidence"]}
        if slots == {"outer"}:
            raise ConnectionError("연결이 끊김")
        if liked == {"navy"}:
            release.wait(20)
        return khaki_first(given)

    llm_says(say)
    monkeypatch.setattr(llm, "TIMEOUT", 0.3)
    for person, liked in (late, NAVY), (broken, COAT), (fine, KHAKI):
        record(session, person[1], WISH, liked)
    batch(session, now)
    release.set()

    assert [tab(person[0]) for person in (late, broken)] == by_score
    assert "TimeoutError" in (orders(session, late[1])[-1].error or "")
    assert "ConnectionError" in (orders(session, broken[1])[-1].error or "")
    assert orders(session, fine[1])[-1].shown
    assert names(tab(fine[0])["items"])[:2] == ["카키 바지", "검은 바지"]


def test_이유는_그_상품의_점수를_올린_행동에서만_고른다(
    session: Session, a: tuple[TestClient, UUID], llm_says: Callable[[Say], list[Given]]
) -> None:
    record(session, a[1], ActionKind.CART_ADD, COAT, size="F", quantity=1)
    record(session, a[1], WISH, NAVY)
    record(session, a[1], VIEW, TWIN)

    def say(given: Given) -> list[Given]:
        number = {e["action"]: e["number"] for e in given["evidence"]}
        # 남색 바지에는 약한 조회를 고르고, 나머지에는 코트를 담은 것을 댄다
        return [
            {
                "candidate": c["number"],
                "evidence": [number["view"], number["view"]]
                if c["slot"] == "bottom" and color(c) == "navy"
                else [number["cart_add"]],
                "reason": "연예인이 입었어요",
            }
            for c in given["candidates"]
            if c["slot"] == "outer" or color(c) != "black"
        ]

    llm_says(say)
    batch(session)

    clothes = tab(a[0])
    assert orders(session, a[1])[-1].shown
    # 점수대로면 찜이 먼저지만 LLM이 고른 조회만 나온다. 두 번 골라도 하나다
    assert [r["kind"] for r in reasons(clothes, "남색 바지 2")] == ["view"]
    assert reasons(clothes, "남색 바지 2")[0]["attributes"] == ["color", "fit"]
    assert reasons(clothes, "카키 바지") == reasons(clothes, "검은 바지") == []
    assert [r["after"] for r in reasons(clothes, "남색 코트")] == ["남색 코트"]
    assert "연예인" not in a[0].get("/api/home").text


def test_이유를_고르지_않으면_점수를_가장_많이_올린_행동이다(
    session: Session, a: tuple[TestClient, UUID], llm_says: Callable[[Say], list[Given]]
) -> None:
    record(session, a[1], WISH, NAVY)
    llm_says(khaki_first)
    batch(session)

    assert orders(session, a[1])[-1].shown
    assert [r["kind"] for r in reasons(tab(a[0]), "남색 바지 2")] == ["wish"]


def test_이름과_이메일과_치수와_회원_ID를_LLM에_보내지_않는다(
    session: Session, a: tuple[TestClient, UUID], llm_says: Callable[[Say], list[Given]]
) -> None:
    agree(a[0])
    sizes = {"chest": 96.4, "waist": 78.6}
    assert a[0].put("/api/me/measurements", json=sizes).status_code == 200
    change(session, a[1], BLACK, NAVY)
    record(session, a[1], WISH, ROSE)
    buy(session, a[1], KHAKI)
    asked = llm_says(khaki_first)
    batch(session)

    assert len(asked) >= 2
    # 보내는 칸을 모두 적어 둔다. 새로 더하면 이 시험이 먼저 떨어진다
    for given in asked:
        assert set(given) == {"evidence", "candidates"}
        for clue in given["evidence"]:
            assert set(clue) == {
                "number",
                "action",
                "slot",
                "strength",
                "chosen",
                "dropped",
            }
        for candidate in given["candidates"]:
            assert set(candidate) == {
                "number",
                "slot",
                "attributes",
                "popular",
                "like_owned",
            }
    sent = json.dumps(asked, ensure_ascii=False)
    private = ["a@example.com", "@", str(a[1]), "96.4", "78.6", "바지", str(NAVY)]
    assert [word for word in private if word in sent] == []


def test_후보를_섞어_넣고_흔들리는_정도를_잰다(
    session: Session, llm_says: Callable[[Say], list[Given]]
) -> None:
    for table in (Action, Product, User):
        session.execute(delete(table))
    given = llm_order.shortlists(session, 2)

    # 받은 순서를 그대로 답하는 LLM은 섞는 만큼 흔들린다
    asked = llm_says(lambda g: [{"candidate": c["number"]} for c in g["candidates"]])
    fixed = llm_order.measure(given, shuffle=False, repeats=3)
    mixed = llm_order.measure(given, shuffle=True, repeats=3)
    assert len(asked) == 2 * 3 * len(given)
    assert (set(fixed.top), set(fixed.pairs)) == ({1.0}, {1.0})
    assert max(mixed.pairs) < 0.8 and min(mixed.top) < 1
    assert mixed.cost_usd == Decimal("0.0012") * mixed.asked

    # 넣은 순서를 보지 않는 LLM은 섞어도 그대로다
    llm_says(
        lambda g: [
            {"candidate": c["number"]}
            for c in sorted(
                g["candidates"], key=lambda c: json.dumps({**c, "number": 0})
            )
        ]
    )
    steady = llm_order.measure(given, shuffle=True, repeats=3)
    assert min(steady.pairs) > 0.95  # 속성이 모두 같은 상품끼리만 바뀐다

    llm_says(lambda g: "")
    broken = llm_order.measure(given, shuffle=True, repeats=2)
    assert broken.failed == broken.asked and broken.pairs == []


def test_배치도_매번_섞어_넣는다(
    session: Session, a: tuple[TestClient, UUID], llm_says: Callable[[Say], list[Given]]
) -> None:
    asked = llm_says(khaki_first)
    for _ in range(12):
        record(session, a[1], WISH, NAVY)
        batch(session)

    mine = [g for g in asked if any(e["action"] == "wish" for e in g["evidence"])]
    shown = {tuple(map(color, given["candidates"])) for given in mine}
    assert len(mine) == 12 and len(shown) > 1


def test_산_것과_찜한_것과_지운_근거는_LLM에도_가지_않는다(
    session: Session, a: tuple[TestClient, UUID], llm_says: Callable[[Say], list[Given]]
) -> None:
    asked = llm_says(khaki_first)
    change(session, a[1], BLACK, TWIN)
    wish(a[0], NAVY)
    buy(session, a[1], KHAKI)
    batch(session)

    def mine() -> Given:
        """남색 바지 2를 고른 사람은 a뿐이다."""
        return next(
            g for g in reversed(asked) if "swap" in {e["action"] for e in g["evidence"]}
        )

    assert {"navy", "black"} == {color(c) for c in mine()["candidates"]}
    assert len(mine()["candidates"]) == 3  # 검은 바지, 남색 바지 2, 남색 코트
    assert names(tab(a[0])["items"])[0] == "검은 바지"  # LLM의 순서다
    assert not {"남색 바지", "카키 바지"} & set(names(tab(a[0])["items"]))
    assert {e["action"] for e in mine()["evidence"]} == {"swap", "wish", "purchase"}

    assert a[0].delete(f"/api/me/memory/product:{NAVY}").status_code == 204
    batch(session)
    assert {e["action"] for e in mine()["evidence"]} == {"swap", "purchase"}
    sources = [r["source"] for i in tab(a[0])["items"] for r in i["reasons"]]
    assert sources and f"product:{NAVY}" not in sources


def test_묻는_동안_근거를_지울_수_있고_그_답은_쓰지_않는다(
    session: Session, a: tuple[TestClient, UUID], llm_says: Callable[[Say], list[Given]]
) -> None:
    now = datetime.now(UTC) + timedelta(hours=1)
    batch(session, now)  # 팬들의 홈을 먼저 만들어 둔다
    codes = []

    def say(given: Given) -> list[Given]:
        # 배치가 표를 잠근 채 묻는다면 이 요청이 끝나지 않아 시간을 넘긴다
        response = a[0].delete(f"/api/me/memory/product:{NAVY}")
        codes.append(response.status_code)
        return khaki_first(given)

    llm_says(say)
    record(session, a[1], WISH, NAVY)
    record(session, a[1], WISH, COAT)
    batch(session, now)

    assert codes == [204]
    [run] = orders(session, a[1])
    assert run.error is None and not run.shown
    assert names(tab(a[0])["items"])[0] != "카키 바지"
    assert batch(session, now) == 1  # 지운 것은 다음 배치가 반영한다


def test_묻는_동안_상품이_지워지거나_탈퇴해도_배치는_끝난다(
    session: Session,
    a: tuple[TestClient, UUID],
    b: tuple[TestClient, UUID],
    llm_says: Callable[[Say], list[Given]],
) -> None:
    now = datetime.now(UTC) + timedelta(hours=1)
    batch(session, now)

    def say(given: Given) -> list[Given]:
        gone = (
            delete(User).where(User.id == b[1])
            if given["evidence"][0]["slot"] == "outer"
            else delete(Product).where(Product.id == TWIN)
        )
        with Session(get_engine()) as other:
            other.execute(gone)
            other.commit()
        return khaki_first(given)

    llm_says(say)
    record(session, a[1], WISH, NAVY)
    record(session, b[1], WISH, COAT)
    batch(session, now)

    assert bottoms(tab(a[0])) == ["카키 바지", "검은 바지", "남색 바지"]
    assert orders(session, a[1])[0].shown
    assert orders(session, b[1]) == []


def test_그_탭에서_한_행동이_없으면_묻지_않는다(
    session: Session, a: tuple[TestClient, UUID], llm_says: Callable[[Say], list[Given]]
) -> None:
    llm_says(khaki_first)
    record(session, a[1], WISH, NAVY)
    batch(session)

    assert len(orders(session, a[1])) == 1
    assert orders(session, a[1], "makeup") == []
    assert names(tab(a[0], "makeup")["items"])[0] == "빨간 립"
