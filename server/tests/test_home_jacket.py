"""저장한 재킷에 맞춘 홈 추천(#108). 코디를 저장하고, 배치를 돌리고, API로 홈을 본다."""

from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session
from test_compose import put
from test_home import (
    Given,
    Say,
    Tab,
    batch,
    buy,
    join,
    llm_says,  # noqa: F401  LLM 자리를 바꿔 끼우는 fixture
    memory,
    names,
    orders,
    reasons,
    tab,
    wish,
)
from test_preference import change
from test_tryon import decide, swap, work

from app.catalog.models import Product, ProductSize
from app.contract import ColorName, ProductKind
from app.outfit.models import Outfit, OutfitItem
from app.reco.log import Slot, mark_swap, record_purchase
from app.reco.models import ActionKind

RED, NAVY, GREY, FOURTH = (UUID(int=n) for n in range(401, 405))
SHIRT, SHIRT2, SHIRT3, SHIRT4, CLASH = (UUID(int=n) for n in range(411, 416))
PANTS, PANTS2, PANTS3, PANTS4 = (UUID(int=n) for n in range(421, 425))
NAMES = {
    RED: "빨간 재킷",
    NAVY: "남색 재킷",
    GREY: "회색 재킷",
    FOURTH: "넷째 재킷",
    SHIRT: "셔츠 1",
    SHIRT2: "셔츠 2",
    SHIRT3: "셔츠 3",
    SHIRT4: "셔츠 4",
    CLASH: "초록 셔츠",
    PANTS: "바지 1",
    PANTS2: "바지 2",
    PANTS3: "바지 3",
    PANTS4: "바지 4",
}
# 바지 1만 색이 달라서, 바지를 바꾸면 하의의 취향을 배운다
COLORS = {RED: ColorName.RED, CLASH: ColorName.GREEN, PANTS: ColorName.WHITE}
PHOTO = "/api/product-images/pants-navy-solid.png"
Me = tuple[TestClient, UUID]


@pytest.fixture(autouse=True)
def closet(session: Session) -> None:
    """초록 셔츠만 빨간 재킷과 어울리지 않는다. 랭킹 기록은 없어 인기는 모두 같다."""
    for product_id, name in NAMES.items():
        part = "outer" if "재킷" in name else "top" if "셔츠" in name else "bottom"
        color = COLORS.get(product_id, ColorName.BLACK)
        put(session, part, color, id=product_id, name=name, image_url=PHOTO)
    put(session, "shoes", name="신발")  # 모두 14개라 홈에 다 보인다


@pytest.fixture
def a(session: Session) -> Me:
    return join(session, "a")


@pytest.fixture
def b(session: Session) -> Me:
    return join(session, "b")


def outfit(session: Session, *products: UUID) -> UUID:
    items = [OutfitItem(position=i, product_id=p) for i, p in enumerate(products)]
    made = Outfit(id=uuid4(), name=str(uuid4()), position=0, items=items)
    session.add(made)
    session.commit()
    return made.id


def save(session: Session, me: Me, jacket: UUID = RED) -> UUID:
    """그 재킷이 든 코디를 저장한다."""
    made = outfit(session, jacket, SHIRT, PANTS)
    assert me[0].put(f"/api/me/outfits/{made}").status_code == 204
    return made


def keep(session: Session, me: Me, jacket: UUID = RED) -> UUID:
    """그 재킷을 남기고 바지를 바꿔 본다."""
    kept = {Slot.OUTER: str(jacket), Slot.TOP: str(SHIRT)}
    swap_id = change(session, me[1], PANTS, PANTS2, kept=kept)
    session.commit()
    return swap_id


def fitted(found: Tab) -> dict[str, str]:
    """재킷에 맞춘 상품과 그 재킷의 이름. 모두 맨 앞에 이어져 있어야 한다."""
    jackets = [
        next((r["after"] for r in item["reasons"] if r["kind"] == "jacket"), None)
        for item in found["items"]
    ]
    count = sum(jacket is not None for jacket in jackets)
    assert None not in jackets[:count]
    return {
        name: jacket
        for name, jacket in zip(names(found["items"]), jackets, strict=True)
        if jacket
    }


def parts(found: Sequence[str]) -> list[str]:
    return [name.split()[0] for name in found]


def test_입어_보기에서_재킷을_남기고_하의를_바꾼_뒤_저장하면_맞춘_옷이_먼저_나온다(
    session: Session, a: Me
) -> None:
    look = outfit(session, RED, SHIRT, PANTS)
    response = a[0].post("/api/tryons", json={"outfit_id": str(look)})
    url = f"/api/tryons/{response.json()['id']}"
    work()
    job = swap(a[0], url, PANTS2).json()["candidate"]["job_id"]
    work()
    assert decide(a[0], url, job, "keep").status_code == 200
    batch(session)
    assert fitted(tab(a[0])) == {}  # 아직 저장하지 않았다

    assert a[0].put(f"/api/me/outfits/{look}").status_code == 204
    batch(session)

    found = tab(a[0])
    assert found["personal"]
    assert parts(list(fitted(found))) == ["셔츠", "바지"] * 3
    assert set(fitted(found).values()) == {"빨간 재킷"}
    # 어울리지 않는 셔츠는 재킷에 맞춘 것이 아니다. 뒤에는 나올 수 있다
    assert "초록 셔츠" not in fitted(found)
    assert "초록 셔츠" in names(found["items"])
    assert len(set(names(found["items"]))) == len(found["items"])
    assert reasons(found, "셔츠 1")[0] == {
        "source": f"jacket:{RED}",
        "kind": "jacket",
        "slot": "outer",
        "after": "빨간 재킷",
        "before": None,
        "attributes": [],
    }
    # 메이크업 탭은 그대로다
    assert fitted(tab(a[0], "makeup")) == {}


def test_말로_셔츠를_고쳐_저장해도_남긴_재킷에_맞춘다(session: Session, a: Me) -> None:
    look = outfit(session, RED, SHIRT, PANTS)
    body = {"id": str(uuid4()), "items": [str(i) for i in (RED, SHIRT2, PANTS)]}
    assert a[0].post(f"/api/outfits/{look}/edits", json=body).status_code == 201
    batch(session)
    assert set(fitted(tab(a[0])).values()) == {"빨간 재킷"}


def test_재킷을_바꾼_코디에는_맞출_재킷이_없다(session: Session, a: Me) -> None:
    look = outfit(session, RED, SHIRT, PANTS)
    body = {"id": str(uuid4()), "items": [str(i) for i in (NAVY, SHIRT2, PANTS)]}
    assert a[0].post(f"/api/outfits/{look}/edits", json=body).status_code == 201
    batch(session)
    assert fitted(tab(a[0])) == {}


def test_저장만_하거나_바꾸기만_하면_지금까지의_홈과_같다(
    session: Session, a: Me, b: Me
) -> None:
    change(session, a[1], PANTS, PANTS2)
    keep(session, b)  # 빨간 재킷을 남겼지만 저장한 것은 남색 재킷이다
    save(session, b, NAVY)
    batch(session)
    plain, other = tab(a[0])["items"], tab(b[0])["items"]
    assert names(plain) == names(other)

    save(session, a)  # 저장했지만 재킷을 남기고 바꿔 보지는 않았다
    batch(session)
    assert tab(a[0])["items"] == plain


@pytest.mark.parametrize("mark", [ActionKind.ONLY_THIS_TIME, ActionKind.AWKWARD_REVERT])
def test_이번만과_어색해서_되돌린_것은_재킷을_남긴_것으로_세지_않는다(
    session: Session,
    a: Me,
    mark: Literal[ActionKind.ONLY_THIS_TIME, ActionKind.AWKWARD_REVERT],
) -> None:
    save(session, a)
    swap_id = keep(session, a)
    mark_swap(session, a[1], swap_id, mark)
    batch(session)
    assert fitted(tab(a[0])) == {}


def test_기준을_지우면_다음_추천부터_빠지고_되돌리면_돌아온다(
    session: Session, a: Me, b: Me
) -> None:
    save(session, a)
    keep(session, a)
    batch(session)
    before = tab(a[0])["items"]
    [basis] = [r for r in memory(a[0])["remembered"] if r["kind"] == "jacket"]
    assert (basis["slot"], basis["after"]) == ("outer", "빨간 재킷")
    url = f"/api/me/memory/{basis['source']}"

    assert b[0].delete(url).status_code == 404  # 남의 기준
    assert a[0].delete(url).status_code == 204
    assert a[0].delete(url).status_code == 204
    assert tab(a[0])["items"] == before  # 화면은 다음 배치에서 바뀐다
    assert [r["kind"] for r in memory(a[0])["remembered"]] == ["swap"]
    batch(session)
    assert fitted(tab(a[0])) == {}

    assert a[0].put(url).status_code == 204
    batch(session)
    assert tab(a[0])["items"] == before

    # 지운 뒤에 그 재킷을 남기고 다시 바꿔 보면 새 행동이다
    assert a[0].delete(url).status_code == 204
    keep(session, a)
    batch(session)
    assert set(fitted(tab(a[0])).values()) == {"빨간 재킷"}


def test_바꿔_본_근거를_지우거나_저장을_취소해도_빠진다(
    session: Session, a: Me
) -> None:
    look = save(session, a)
    swap_id = keep(session, a)
    batch(session)
    url = f"/api/me/memory/swap:{swap_id}"

    assert a[0].delete(url).status_code == 204
    batch(session)
    assert fitted(tab(a[0])) == {}
    assert a[0].put(url).status_code == 204
    later = datetime.now(UTC) + timedelta(hours=1)
    batch(session, later)
    assert fitted(tab(a[0]))

    # 새 행동이 없어도 저장을 취소하면 다시 만든다
    assert batch(session, later) == 0
    assert a[0].delete(f"/api/me/outfits/{look}").status_code == 204
    assert batch(session, later) == 1
    assert fitted(tab(a[0])) == {}


def test_산_것과_찜한_것과_살_수_없는_것은_맞춘_옷에_없다(
    session: Session, a: Me
) -> None:
    save(session, a)
    keep(session, a)
    buy(session, a[1], SHIRT)
    wish(a[0], PANTS3)
    session.execute(update(Product).where(Product.id == SHIRT2).values(price=None))
    session.execute(
        update(ProductSize).where(ProductSize.product_id == PANTS4).values(stock=0)
    )
    # 재킷이 품절이어도 저장해 둔 것이라 기준으로 쓴다
    session.execute(
        update(ProductSize).where(ProductSize.product_id == RED).values(stock=0)
    )
    batch(session)

    found = tab(a[0])
    assert {"셔츠 1", "바지 3", "바지 4"}.isdisjoint(names(found["items"]))
    assert "셔츠 2" in names(found["items"])  # 가격이 없어도 추천은 한다
    assert set(fitted(found)) == {"셔츠 3", "셔츠 4", "바지 1", "바지 2"}


def test_맞출_하의가_없으면_셔츠만_맞춘다(session: Session, a: Me) -> None:
    save(session, a)
    keep(session, a)
    buy(session, a[1], PANTS, PANTS2, PANTS3, PANTS4)
    batch(session)
    assert parts(list(fitted(tab(a[0])))) == ["셔츠"] * 3

    buy(session, a[1], SHIRT, SHIRT2, SHIRT3, SHIRT4, CLASH)
    batch(session)
    assert fitted(tab(a[0])) == {}


def test_산_재킷은_기준이_아니고_취소하면_돌아온다(session: Session, a: Me) -> None:
    save(session, a)
    keep(session, a)
    order = buy(session, a[1], RED)
    batch(session)
    assert fitted(tab(a[0])) == {}
    assert "jacket" not in {r["kind"] for r in memory(a[0])["remembered"]}

    lines = [(RED, "F", 1)]
    record_purchase(session, a[1], order, lines, ActionKind.PURCHASE_CANCEL)
    batch(session)
    assert set(fitted(tab(a[0])).values()) == {"빨간 재킷"}


def test_재킷이_지워지면_맞춘_추천도_바로_빠진다(session: Session, a: Me) -> None:
    save(session, a)
    keep(session, a)
    batch(session)
    matched = set(fitted(tab(a[0])))

    session.execute(delete(Product).where(Product.id == RED))
    session.commit()

    left = tab(a[0])
    assert left["items"]
    assert matched.isdisjoint(names(left["items"]))  # 까닭 없이 맨 앞에 두지 않는다
    assert [r["kind"] for r in memory(a[0])["remembered"]] == ["swap"]
    keep(session, a)
    batch(session)
    assert fitted(tab(a[0])) == {}
    assert matched <= set(names(tab(a[0])["items"]))


def test_재킷이_여럿이면_최근_것부터_셋까지_한_벌씩_번갈아_맞춘다(
    session: Session, a: Me
) -> None:
    for jacket in (FOURTH, RED, NAVY):
        save(session, a, jacket)
        keep(session, a, jacket)
    batch(session)
    found = list(fitted(tab(a[0])).values())
    assert found == ["남색 재킷"] * 2 + ["빨간 재킷"] * 2 + ["넷째 재킷"] * 2

    save(session, a, GREY)
    keep(session, a, GREY)
    batch(session)
    found = list(fitted(tab(a[0])).values())
    assert found == ["회색 재킷"] * 2 + ["남색 재킷"] * 2 + ["빨간 재킷"] * 2
    kinds = [r["after"] for r in memory(a[0])["remembered"] if r["kind"] == "jacket"]
    assert kinds == ["회색 재킷", "남색 재킷", "빨간 재킷"]

    # 하나를 지우면 다음 것이 그 자리에 온다
    assert a[0].delete(f"/api/me/memory/jacket:{GREY}").status_code == 204
    batch(session)
    assert set(fitted(tab(a[0])).values()) == {"남색 재킷", "빨간 재킷", "넷째 재킷"}


def test_합성_상품인_재킷은_기준이_아니다(session: Session, a: Me) -> None:
    save(session, a)
    keep(session, a)
    session.execute(
        update(Product).where(Product.id == RED).values(kind=ProductKind.SYNTHETIC)
    )
    batch(session)
    assert fitted(tab(a[0])) == {}


def test_LLM이_뒤로_보내도_재킷에_맞춘_것이_먼저다(
    session: Session,
    a: Me,
    llm_says: Callable[[Say], list[Given]],  # noqa: F811
) -> None:
    save(session, a)
    keep(session, a)
    batch(session)
    before = list(fitted(tab(a[0])))

    # 상의와 하의를 맨 뒤로 보내고, 신발과 아우터를 앞에 둔다
    def worst(given: Given) -> list[Given]:
        back = ("top", "bottom")
        ranked = sorted(given["candidates"], key=lambda c: c["slot"] in back)
        return [{"candidate": c["number"], "evidence": [1]} for c in ranked]

    asked = llm_says(worst)
    keep(session, a)
    batch(session)

    after = tab(a[0])
    assert asked
    assert set(fitted(after)) == set(before)
    assert set(fitted(after).values()) == {"빨간 재킷"}
    last = orders(session, a[1])[-1]
    assert last.shown and last.llm_order
    said = {str(p.id): p.name for p in session.scalars(select(Product))}
    assert names(after["items"]) == [said[i] for i in last.llm_order]
    # 뒤쪽은 LLM의 순서를 따른다
    assert names(after["items"])[len(before)].split()[0] not in ("셔츠", "바지")
