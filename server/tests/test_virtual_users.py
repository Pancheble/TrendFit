"""가상 사용자 실험(#61, #111)의 짧은 점검. 실험 전체는 CI에서 돌리지 않는다."""

from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.catalog.models import Product, Seller
from app.reco.log import Slot
from app.reco.models import Action
from app.reco.ranking import popularity
from app.shop.models import User
from experiments.virtual_users import (
    FIXES,
    KINDS,
    KNOWN_FIXES,
    METHODS,
    NEW,
    NOW,
    SETTINGS,
    SIMPLEST,
    Item,
    simulate,
)


def test_작게_돌리면_모든_방법이_나오고_두_번_돌려도_같다(session: Session) -> None:
    def run() -> object:
        for table in (Action, User, Product, Seller):
            session.execute(delete(table))
        return simulate(session, 1, fixes=list(FIXES), people=1, checkpoints=(0, 5))

    once = run()

    assert once == run()
    assert isinstance(once, dict)
    fixed = {f"{way}+{fix}" for way in (*SETTINGS, "outfit") for fix in FIXES}
    assert set(once) == set(SETTINGS) | set(METHODS) | fixed
    # 행동이 없으면 고친 방법은 인기순과 똑같다
    for fix in FIXES:
        for kind in KINDS:
            assert once[f"ours+{fix}"][kind][0] == once["popular"][kind][0]
    for by_kind in once.values():
        assert set(by_kind) == set(KINDS)
        assert all(0 <= rate <= 1 for rates in by_kind.values() for rate in rates)


def test_기록_없는_상품을_섞어도_행동이_없으면_인기순과_같다(session: Session) -> None:
    fixes = [NOW, *KNOWN_FIXES]
    hits = simulate(
        session,
        1,
        {"ours": SETTINGS["ours"]},
        baselines=False,
        fixes=fixes,
        people=1,
        checkpoints=(0, 5),
        cold=20,
    )

    for kind in KINDS:
        for what in ("", NEW):
            baseline = hits["popular" + what][kind][0]
            assert all(hits[f"ours+{f}{what}"][kind][0] == baseline for f in fixes)


def test_홈의_인기는_실험에서_고른_방법과_같다() -> None:
    ranks = {UUID(int=n): score for n, score in enumerate([1, 1, 4, 9])}
    items = [Item(UUID(int=n), Slot.SHOES, "F", {}) for n in range(6)]

    chosen = KNOWN_FIXES[SIMPLEST](items, ranks)

    popular = popularity((id, Slot.SHOES, score) for id, score in ranks.items())
    assert chosen == {item.id: popular.get(item.id, 0) for item in items}
