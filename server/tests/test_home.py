"""개인화 홈과 기억한 취향. 행동을 쌓고, 배치를 돌리고, API로 홈과 기억을 본다."""

import subprocess
import sys
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, insert, select, text
from sqlalchemy.orm import Session
from test_measurements import member
from test_preference import attributes, change
from test_products import product
from test_ranking import people

from app.catalog.models import Product, ProductSize
from app.contract import ProductKind
from app.outfit.models import Outfit, OutfitSave
from app.reco import home, ranking
from app.reco.log import Slot, record, record_purchase
from app.reco.models import Action, ActionKind, Home
from app.shop.models import User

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
    now = datetime.now(UTC)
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
