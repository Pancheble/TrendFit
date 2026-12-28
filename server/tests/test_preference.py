"""칸별 취향 배치. 행동을 쌓고, 배치를 돌리고, 다음 모듈이 읽는 load로 결과를 본다."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from test_products import product
from test_ranking import people
from test_tryon import LIP, SKIRT, decide, me, start, swap, work  # noqa: F401

from app.catalog.models import Product, ProductSize
from app.contract import Attributes
from app.db import get_engine
from app.reco import log, ranking
from app.reco.log import Slot, Swap, mark_swap, record, record_purchase, record_swap
from app.reco.models import Action, ActionKind, SlotPreference
from app.reco.preference import HALF_LIFE_DAYS, Taste, load, rebuild
from app.shop.models import User

BLACK, NAVY, PLAIN, ROSE, RED, CREAM = (UUID(int=n) for n in range(101, 107))
Tastes = dict[tuple[str, str, str], Taste]
Mark = ActionKind.ONLY_THIS_TIME, ActionKind.AWKWARD_REVERT


def attributes(category: str, color: str | None, **rest: Any) -> Attributes:
    lab = {"name": color, "l": 50, "a": 0, "b": 0} if color else None
    return Attributes.model_validate({"category": category, "color": lab, **rest})


@pytest.fixture
def catalog(session: Session) -> None:
    """하의 셋(PLAIN은 색을 모른다), 립 둘, 스킨케어 하나. 인기는 검은 하의에 있다."""
    for product_id, found in {
        BLACK: attributes("bottom", "black", fit="slim", materials=["denim", "cotton"]),
        NAVY: attributes("bottom", "navy", fit="slim", materials=["wool", "cotton"]),
        PLAIN: attributes("bottom", None, fit="regular"),
        ROSE: attributes("lip", "pink"),
        RED: attributes("lip", "red"),
        CREAM: attributes("skincare", "white"),
    }.items():
        session.add(
            product(
                id=product_id,
                image_url="/api/product-images/pants-navy-solid.png",
                attributes=found,
            )
        )
    session.commit()
    for fan in people(session, 3):
        record(session, fan, ActionKind.PURCHASE, BLACK)
        record(session, fan, ActionKind.PURCHASE, RED)
    ranking.rebuild(session)


@pytest.fixture
def user(session: Session, catalog: None) -> UUID:
    return people(session, 1)[0]


def change(
    session: Session,
    user: UUID,
    before: UUID | str | None,
    after: UUID | str,
    slot: Slot = Slot.BOTTOM,
    kept: dict[Slot, str] | None = None,
) -> UUID:
    swap_id = uuid4()
    record_swap(
        session,
        user,
        Swap(
            swap_id=swap_id,
            slot=slot,
            before=before and str(before),
            after=str(after),
            kept=kept or {},
        ),
    )
    return swap_id


def run(session: Session, user: UUID, as_of: datetime | None = None) -> Tastes:
    session.commit()
    rebuild(session, as_of)
    return load(session, user)


def slot_of(tastes: Tastes, slot: str) -> Tastes:
    return {key: taste for key, taste in tastes.items() if key[0] == slot}


def everything(session: Session) -> list[tuple[Any, ...]]:
    session.rollback()
    table = SlotPreference.__table__
    return [tuple(r) for r in session.execute(select(table).order_by(*table.c))]


def test_바꾸고_남기면_그_칸에서_바꾼_쪽의_속성이_오른다(
    session: Session, user: UUID
) -> None:
    before = run(session, user)

    change(session, user, BLACK, NAVY)
    after = run(session, user)

    navy, black = ("bottom", "color", "navy"), ("bottom", "color", "black")
    assert after[navy].score > 0
    assert after[black].score < before[black].score
    assert after[navy].confidence > 0
    # 소재는 다른 것만 배우고, 둘이 같은 핏은 그대로다
    wool, denim = ("bottom", "material", "wool"), ("bottom", "material", "denim")
    assert after[wool].score > 0
    assert after[denim].score < before[denim].score
    assert after["bottom", "fit", "slim"] == before["bottom", "fit", "slim"]


def test_품절이라_바꾼_것은_버린_쪽을_싫어한_것으로_세지_않는다(
    session: Session, user: UUID
) -> None:
    other = people(session, 1)[0]
    change(session, user, BLACK, NAVY)  # 재고가 있을 때 바꿨다
    session.get_one(Product, BLACK).sizes = [ProductSize(size="M", position=0, stock=0)]
    session.commit()
    change(session, other, BLACK, NAVY)

    disliked, sold_out = run(session, user), load(session, other)
    navy, black = ("bottom", "color", "navy"), ("bottom", "color", "black")
    assert sold_out[navy].score == disliked[navy].score
    assert sold_out[black].score > disliked[black].score


def test_립과_헤어를_바꿔도_옷의_취향은_그대로다(session: Session, user: UUID) -> None:
    record(session, user, ActionKind.WISH, NAVY)
    before = run(session, user)

    change(session, user, RED, ROSE, Slot.LIP, kept={Slot.BOTTOM: str(BLACK)})
    change(session, user, None, "bob", Slot.HAIR, kept={Slot.BOTTOM: str(BLACK)})
    after = run(session, user)

    assert slot_of(after, "bottom") == slot_of(before, "bottom")
    assert after["lip", "color", "pink"].score > 0
    assert after["hair", "style", "bob"].score > 0


def test_기록이_없으면_인기이고_쌓일수록_개인_쪽으로_간다(
    session: Session, user: UUID
) -> None:
    black, navy = ("bottom", "color", "black"), ("bottom", "color", "navy")
    seen = [run(session, user)]
    assert seen[0][black] == Taste(1.0, 0.0)  # 랭킹 점수가 모두 검은색에 있다
    assert navy not in seen[0]

    for _ in range(12):
        change(session, user, BLACK, NAVY)
        seen.append(run(session, user))

    first, last = seen[1], seen[-1]
    assert first[black].score > first[navy].score  # 한 번으로는 아직 인기 쪽이다
    assert last[navy].score > last[black].score
    for key, sign in ((navy, 1), (black, -1)):
        steps = [tastes[key].score * sign for tastes in seen[1:]]
        assert steps == sorted(set(steps))
    sure = [tastes[black].confidence for tastes in seen]
    assert sure == sorted(set(sure))


def test_오래된_행동은_약해진다(session: Session, user: UUID) -> None:
    now = datetime.now(UTC)
    change(session, user, BLACK, NAVY)
    record(session, user, ActionKind.WISH, ROSE)

    fresh = run(session, user, now)
    old = run(session, user, now + timedelta(days=HALF_LIFE_DAYS))
    ancient = run(session, user, now + timedelta(days=HALF_LIFE_DAYS * 40))

    for key in (("bottom", "color", "navy"), ("lip", "color", "pink")):
        assert fresh[key].score > old[key].score > ancient[key].score
        assert fresh[key].confidence > old[key].confidence > ancient[key].confidence
    assert ancient["bottom", "color", "black"].score == pytest.approx(1)  # 다시 인기


@pytest.mark.parametrize("mark", Mark)
def test_이번만과_어색해서_되돌린_것은_배우지_않는다(
    session: Session, user: UUID, mark: Any
) -> None:
    other = people(session, 1)[0]
    before = run(session, user)

    marked = change(session, user, BLACK, NAVY)
    mark_swap(session, user, marked, mark)
    assert run(session, user) == before

    # 남의 표시는 내 것에 영향이 없다
    kept = change(session, user, BLACK, NAVY)
    mark_swap(session, other, kept, mark)
    assert run(session, user) != before


@pytest.mark.parametrize("choice", ["only_this_time", "awkward"])
def test_표시를_남기지_못하면_바꾼_것도_남지_않는다(
    me: TestClient,  # noqa: F811
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
    choice: str,
) -> None:
    url = start(me)
    job = swap(me, url, SKIRT).json()["candidate"]["job_id"]
    work()

    class Broken:
        """표시를 넣을 때만 DB 오류를 낸다."""

        def values(self, **values: Any) -> Any:
            if values["kind"] in Mark:
                values["user_id"] = uuid4()  # 없는 회원이라 외래 키에 걸린다
            return insert(Action).values(**values)

    monkeypatch.setattr(log, "insert", lambda _: Broken())

    chosen = decide(me, url, job, choice)

    assert chosen.status_code == 200  # 고른 것은 그대로 된다
    assert chosen.json()["candidate"] is None
    assert session.scalar(select(func.count()).select_from(Action)) == 0


def test_행동_하나를_지우면_처음부터_없던_것과_같다(
    session: Session, user: UUID
) -> None:
    twin = people(session, 1)[0]
    now = datetime.now(UTC)

    def act(who: UUID, *, extra: bool) -> None:
        change(session, who, BLACK, NAVY)
        record(session, who, ActionKind.WISH, PLAIN)
        if extra:
            record(session, who, ActionKind.CART_ADD, ROSE, size="F", quantity=1)
        change(session, who, None, "bob", Slot.HAIR)
        record(session, who, ActionKind.VIEW, RED)
        session.commit()

    def both() -> None:
        ranking.rebuild(session)
        rebuild(session, now)

    act(user, extra=False)
    both()
    never = everything(session)
    session.execute(delete(Action).where(Action.user_id == user))
    act(user, extra=True)
    both()
    assert everything(session) != never

    session.execute(
        delete(Action).where(Action.user_id == user, Action.kind == ActionKind.CART_ADD)
    )
    both()

    assert everything(session) == never
    act(twin, extra=False)
    assert run(session, twin, now) == load(session, user)


def test_배치가_두_번_돌거나_겹쳐도_결과가_같다(session: Session, user: UUID) -> None:
    now = datetime.now(UTC)
    change(session, user, BLACK, NAVY)
    record(session, user, ActionKind.WISH, ROSE)
    run(session, user, now)
    once = everything(session)
    assert once

    rebuild(session, now)
    assert everything(session) == once

    def batch(_: int) -> int:
        with Session(get_engine()) as own:
            return rebuild(own, now)

    waiting = text("SELECT count(*) FROM pg_locks WHERE NOT granted")
    with ThreadPoolExecutor(3) as pool:
        # 잠가 두고 셋이 모두 줄을 선 것을 본 뒤 풀어서 정말 겹치게 한다
        session.execute(text("LOCK TABLE slot_preferences IN EXCLUSIVE MODE"))
        batches = [pool.submit(batch, n) for n in range(3)]
        deadline = datetime.now(UTC) + timedelta(seconds=10)
        while session.scalar(waiting) != 3 and datetime.now(UTC) < deadline:
            pass
        assert session.scalar(waiting) == 3
        session.commit()
        assert len({b.result() for b in batches}) == 1
    assert everything(session) == once


def test_명령으로_따로_돌려도_된다(session: Session, user: UUID) -> None:
    record(session, user, ActionKind.WISH, ROSE)
    session.commit()

    # 앱을 불러오지 않은 새 프로세스라야 빠진 import가 드러난다
    done = subprocess.run(
        [sys.executable, "-m", "app.reco.preference"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0, done.stderr
    assert load(session, user)["lip", "color", "pink"].confidence > 0


def test_저장만_똑같이_한_두_사람은_같다(session: Session, catalog: None) -> None:
    one, two = people(session, 2)
    # 순서와 시각이 달라도 같은 날이면 같다
    for who, saved in ((one, (BLACK, PLAIN, ROSE)), (two, (ROSE, BLACK, PLAIN))):
        for product_id in saved:
            record(session, who, ActionKind.WISH, product_id)
            session.commit()

    mine = run(session, one)

    assert mine == load(session, two)
    assert mine["lip", "color", "pink"].score > 0

    change(session, two, RED, ROSE, Slot.LIP)
    assert run(session, one) == mine != load(session, two)


@pytest.mark.parametrize(
    ("on", "off", "detail"),
    [
        (ActionKind.WISH, ActionKind.UNWISH, {}),
        (ActionKind.CART_ADD, ActionKind.CART_REMOVE, {"size": "M"}),
        (ActionKind.CART_CHANGE, ActionKind.CART_REMOVE, {"size": "M"}),
        (ActionKind.PURCHASE, ActionKind.PURCHASE_CANCEL, {"order_id": "1"}),
    ],
)
def test_취소한_것은_세지_않는다(
    session: Session, user: UUID, on: ActionKind, off: ActionKind, detail: Any
) -> None:
    before = run(session, user)
    record(session, user, on, NAVY, **detail)
    assert run(session, user) != before

    record(session, user, off, NAVY, **detail)

    assert run(session, user) == before


def test_조회보다_찜이_찜보다_구매가_세다(session: Session, user: UUID) -> None:
    navy = ("bottom", "color", "navy")
    record(session, user, ActionKind.VIEW, NAVY)
    viewed = run(session, user)[navy]
    for _ in range(5):  # 여러 번 눌러도 한 번이다
        record(session, user, ActionKind.WISH, NAVY)
    wished = run(session, user)[navy]
    record_purchase(session, user, uuid4(), [(NAVY, "M", 1)])
    bought = run(session, user)[navy]

    assert 0 < viewed.score < wished.score < bought.score
    assert wished.confidence == pytest.approx(0.25)


def test_모르는_속성과_칸이_없는_상품과_지워진_상품은_건너뛴다(
    session: Session, user: UUID
) -> None:
    before = run(session, user)

    record(session, user, ActionKind.WISH, CREAM)
    record(session, user, ActionKind.WISH, uuid4())
    change(session, user, uuid4(), NAVY)
    change(session, user, BLACK, uuid4())
    assert run(session, user) == before

    change(session, user, PLAIN, NAVY)  # PLAIN의 색을 몰라 핏만 비교한다
    after = run(session, user)
    assert ("bottom", "color", "navy") not in after
    assert after["bottom", "fit", "regular"].score < 0


def test_회원이_지워지면_취향도_지워진다(session: Session, user: UUID) -> None:
    change(session, user, BLACK, NAVY)
    run(session, user)
    session.execute(delete(User).where(User.id == user))

    left = select(func.count()).select_from(SlotPreference)
    assert session.scalar(left.where(SlotPreference.user_id == user)) == 0
