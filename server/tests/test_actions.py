"""행동 기록. API가 아직 없는 구매와 칸 바꾸기는 함수를 바로 부른다."""

from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from test_cart import COAT, SHIRT, add, member, shirt  # noqa: F401

from app.catalog.models import Product
from app.reco.log import Slot, Swap, mark_swap, record_purchase, record_swap
from app.reco.models import Action, ActionKind
from app.shop.models import User

pytestmark = pytest.mark.usefixtures("shirt")


def actions(session: Session) -> list[tuple[str, UUID | None, dict[str, Any]]]:
    session.rollback()  # API가 commit한 것을 새로 읽는다
    rows = session.scalars(select(Action).order_by(Action.id))
    return [(a.kind, a.product_id, a.detail) for a in rows]


def kinds(session: Session) -> list[str]:
    return [kind for kind, _, _ in actions(session)]


def test_조회는_로그인한_회원만_하루에_한_번_남는다(
    session: Session, client: Any
) -> None:
    assert client.get(f"/api/products/{SHIRT}").status_code == 200
    assert actions(session) == []

    me = member("a@example.com")
    for product_id in (SHIRT, SHIRT, COAT):
        assert me.get(f"/api/products/{product_id}").status_code == 200

    assert actions(session) == [("view", SHIRT, {}), ("view", COAT, {})]


def test_조회는_누른_화면과_순서를_남기고_화면마다_한_번이다(session: Session) -> None:
    me = member("a@example.com")
    url = f"/api/products/{SHIRT}"
    for query in ("?from=home&position=3", "?from=home&position=5", "?from=search"):
        assert me.get(url + query).status_code == 200

    assert [detail for _, _, detail in actions(session)] == [
        {"from": "home", "position": 3},
        {"from": "search"},
    ]
    assert me.get(url + "?from=nowhere").status_code == 422
    assert me.get(url + "?from=home&position=0").status_code == 422


def test_버린_상품이_품절이면_서버가_확인해_남긴다(
    session: Session, user: User
) -> None:
    def swap(before: UUID) -> dict[str, Any]:
        one = Swap(
            swap_id=uuid4(),
            slot=Slot.TOP,
            before=str(before),
            after=str(COAT),
            kept={},
            elapsed_ms=1_200,
        )
        record_swap(session, user.id, one)
        session.commit()
        return actions(session)[-1][2]

    saved = swap(SHIRT)
    assert saved["elapsed_ms"] == 1_200
    assert "before_sold_out" not in saved

    for size in session.get_one(Product, SHIRT).sizes:
        size.stock = 0
    session.commit()
    assert swap(SHIRT)["before_sold_out"] is True


def test_찜과_장바구니는_실제로_바뀐_것만_남는다(session: Session) -> None:
    me = member("a@example.com")
    url = f"/api/me/cart/{SHIRT}?size=M"

    me.put(f"/api/me/wishlist/{SHIRT}")
    me.put(f"/api/me/wishlist/{SHIRT}")
    me.delete(f"/api/me/wishlist/{SHIRT}")
    me.delete(f"/api/me/wishlist/{SHIRT}")
    add(me)
    add(me)  # 새로 담은 것이 아니라 수량이 는 것이다
    me.patch(url, json={"quantity": 3})
    me.patch(url, json={"quantity": 3})
    me.patch(url, json={"selected": False})
    add(me)  # 재고를 넘어 실패한 담기
    me.delete(url)
    me.delete(url)

    def line(quantity: int) -> dict[str, Any]:
        return {"size": "M", "quantity": quantity}

    assert actions(session) == [
        ("wish", SHIRT, {}),
        ("unwish", SHIRT, {}),
        ("cart_add", SHIRT, line(1)),
        ("cart_change", SHIRT, line(2)),
        ("cart_change", SHIRT, line(3)),
        ("cart_remove", SHIRT, line(3)),
    ]


@pytest.fixture
def user(session: Session) -> User:
    user = User(email="c@example.com", password_hash="-")
    session.add(user)
    session.commit()
    return user


def test_구매와_취소는_주문마다_한_번만_남는다(session: Session, user: User) -> None:
    order = uuid4()
    lines = [(SHIRT, "M", 2), (COAT, "M", 1)]
    for _ in range(2):
        record_purchase(session, user.id, order, lines)
        record_purchase(session, user.id, order, lines, ActionKind.PURCHASE_CANCEL)
        session.commit()

    assert kinds(session) == ["purchase"] * 2 + ["purchase_cancel"] * 2
    assert actions(session)[0][2] == {
        "order_id": str(order),
        "size": "M",
        "quantity": 2,
    }


def test_칸_바꾸기와_이번만_되돌림_표시(session: Session, user: User) -> None:
    swap = Swap(
        swap_id=uuid4(),
        slot=Slot.LIP,
        before=None,
        after=str(COAT),
        kept={Slot.TOP: str(SHIRT), Slot.HAIR: "bob"},
    )
    for _ in range(2):
        record_swap(session, user.id, swap)
        mark_swap(session, user.id, swap.swap_id, ActionKind.ONLY_THIS_TIME)
        mark_swap(session, user.id, swap.swap_id, ActionKind.AWKWARD_REVERT)
        session.commit()

    assert kinds(session) == ["swap", "only_this_time", "awkward_revert"]
    saved = actions(session)
    assert saved[0][2] == {
        "swap_id": str(swap.swap_id),
        "slot": "lip",
        "before": None,
        "after": str(COAT),
        "kept": {"top": str(SHIRT), "hair": "bob"},
    }
    assert saved[1][2] == {"swap_id": str(swap.swap_id)}


def test_쌓은_원본은_고칠_수_없다(session: Session, user: User) -> None:
    record_purchase(session, user.id, uuid4(), [(SHIRT, "M", 1)])
    session.commit()

    with pytest.raises(DBAPIError, match="append-only"):
        session.execute(update(Action).values(kind=ActionKind.VIEW))
    assert kinds(session) == ["purchase"]


@pytest.fixture
def broken_log(session: Session) -> Iterator[None]:
    """기록을 넣으면 DB가 오류를 내게 한다. 트랜잭션이 실제로 깨지는 실패다."""
    session.execute(
        text("ALTER TABLE actions ADD CONSTRAINT broken CHECK (false) NOT VALID")
    )
    session.commit()
    yield
    session.rollback()
    session.execute(text("ALTER TABLE actions DROP CONSTRAINT broken"))
    session.commit()


@pytest.mark.usefixtures("broken_log")
def test_기록이_실패해도_조회_찜_장바구니는_된다(
    session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    me = member("a@example.com")
    url = f"/api/me/cart/{SHIRT}?size=M"

    assert me.get(f"/api/products/{SHIRT}").status_code == 200
    assert me.put(f"/api/me/wishlist/{SHIRT}").status_code == 204
    assert len(me.get("/api/me/wishlist").json()) == 1
    assert me.delete(f"/api/me/wishlist/{SHIRT}").status_code == 204
    assert me.get("/api/me/wishlist").json() == []
    assert add(me).json()["total"] == 30_000
    assert me.patch(url, json={"quantity": 2}).json()["total"] == 60_000
    assert me.get("/api/me/cart").json()["total"] == 60_000
    assert me.delete(url).json()["groups"] == []
    assert actions(session) == []
    assert "행동 기록 실패" in caplog.text


@pytest.mark.usefixtures("broken_log")
def test_기록이_실패해도_부른_쪽_트랜잭션은_산다(session: Session, user: User) -> None:
    """주문(#44)이 같은 트랜잭션에서 부를 때를 흉내 낸다."""
    product = session.get_one(Product, SHIRT)
    product.sizes[0].stock -= 1
    record_purchase(session, user.id, uuid4(), [(SHIRT, "M", 1)])
    session.commit()

    assert product.sizes[0].stock == 2
    assert session.scalar(select(func.count()).select_from(Action)) == 0
