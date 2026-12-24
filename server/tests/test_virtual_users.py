"""가상 사용자 실험(#61)의 짧은 점검. 실험 전체는 CI에서 돌리지 않는다."""

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.catalog.models import Product, Seller
from app.reco.models import Action
from app.shop.models import User
from experiments.virtual_users import KINDS, METHODS, SETTINGS, simulate


def test_작게_돌리면_모든_방법이_나오고_두_번_돌려도_같다(session: Session) -> None:
    def run() -> object:
        for table in (Action, User, Product, Seller):
            session.execute(delete(table))
        return simulate(session, 1, people=1, checkpoints=(0, 5))

    once = run()

    assert once == run()
    assert isinstance(once, dict)
    assert set(once) == set(SETTINGS) | set(METHODS)
    for by_kind in once.values():
        assert set(by_kind) == set(KINDS)
        assert all(0 <= rate <= 1 for rates in by_kind.values() for rate in rates)
