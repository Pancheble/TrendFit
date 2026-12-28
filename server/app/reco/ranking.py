"""랭킹 배치(ADR-0003). `python -m app.reco.ranking`으로 한 번 돌린다.

점수 = 그 상품에 관심을 둔 사람마다 가장 센 신호 하나의 값을 더한 것.
조회 1, 찜 2, 장바구니 3, 구매 4. 취소한 찜, 장바구니, 구매는 세지 않는다.

- 몇 번을 눌러도 한 사람은 상품 하나에 한 번만 센다.
- 조회 대비 비율을 쓰지 않아서, 한 번 보여 한 번 팔린 상품은 한 사람 몫(4)뿐이다.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.contract import ProductKind
from app.db import get_engine
from app.reco.models import Action, ActionKind, Ranking, RankingRun

VIEW, WISH, CART, PURCHASE = 1, 2, 3, 4


def scores(session: Session) -> dict[UUID, int]:
    viewed: set[tuple[UUID, UUID]] = set()
    wished: dict[tuple[UUID, UUID], bool] = {}
    carted: dict[tuple[UUID, UUID, str], bool] = {}  # 사이즈마다 줄이 따로다
    bought: defaultdict[tuple[UUID, UUID], int] = defaultdict(int)  # 취소 안 한 줄
    # ponytail: 원본 전체를 매번 읽는다. 느려지면 기간을 자르거나 SQL로 집계한다
    rows = session.execute(
        select(Action.user_id, Action.product_id, Action.kind, Action.detail)
        .where(Action.product_id.is_not(None))
        .order_by(Action.id)
        .execution_options(yield_per=1000)
    )
    for user_id, product_id, kind, detail in rows:
        assert product_id is not None
        pair = (user_id, product_id)
        match kind:
            case ActionKind.VIEW:
                viewed.add(pair)
            case ActionKind.WISH | ActionKind.UNWISH:
                wished[pair] = kind == ActionKind.WISH
            case ActionKind.CART_ADD | ActionKind.CART_CHANGE | ActionKind.CART_REMOVE:
                carted[(*pair, detail["size"])] = kind != ActionKind.CART_REMOVE
            case ActionKind.PURCHASE:
                bought[pair] += 1
            case ActionKind.PURCHASE_CANCEL:
                bought[pair] -= 1

    # 약한 신호부터 덮어써서 사람마다 가장 센 것만 남긴다
    strongest = dict.fromkeys(viewed, VIEW)
    strongest |= {pair: WISH for pair, on in wished.items() if on}
    strongest |= {(u, p): CART for (u, p, _), on in carted.items() if on}
    strongest |= {pair: PURCHASE for pair, lines in bought.items() if lines > 0}

    total: defaultdict[UUID, int] = defaultdict(int)
    for (_, product_id), score in strongest.items():
        total[product_id] += score
    return total


def popularity(ranked: Iterable[tuple[UUID, str, int]]) -> dict[UUID, float]:
    """랭킹 기록이 있는 (상품, 칸, 점수) → 상품의 인기(0보다 크고 1보다 작다).

    홈과 코디 조합이 함께 쓴다. 같은 칸의 상품끼리만 견준다. 기록이 없는 상품은 넣지
    않고 부르는 쪽에서 0으로 본다. 함께 견주면 기록 없는 상품이 많을 때 기록 있는
    상품의 인기가 모두 1에 가까워진다.
    점수가 더 낮은 상품의 비율에 같은 점수의 비율 절반을 더한다. 절반이라서 하나뿐이어도
    기록 없는 상품(0)보다 높고, 모두 한 번씩만 봤어도 1이 되지 않는다.
    """
    slots: defaultdict[str, dict[UUID, int]] = defaultdict(dict)
    for product_id, slot, score in ranked:
        slots[slot][product_id] = score
    popular: dict[UUID, float] = {}
    for products in slots.values():
        share, below = {}, 0
        for score, count in sorted(Counter(products.values()).items()):
            share[score] = (below + count / 2) / len(products)
            below += count
        popular |= {product_id: share[score] for product_id, score in products.items()}
    return popular


def rebuild(session: Session) -> int:
    """랭킹을 다시 만들고 순위에 든 상품 수를 돌려준다."""
    # 손으로 돌린 것과 주기 실행이 겹치면 줄을 선다. 읽기는 막지 않는다
    session.execute(text("LOCK TABLE rankings IN EXCLUSIVE MODE"))
    shown = set(
        session.scalars(select(Product.id).where(Product.kind != ProductKind.SYNTHETIC))
    )
    ranked = [
        Ranking(product_id=product_id, score=score)
        for product_id, score in scores(session).items()
        if product_id in shown
    ]
    session.execute(delete(Ranking))
    session.add_all(ranked)
    session.merge(RankingRun(id=1, computed_at=datetime.now(UTC)))
    session.commit()
    return len(ranked)


if __name__ == "__main__":
    with Session(get_engine()) as session:
        print(f"랭킹 갱신: 상품 {rebuild(session)}개")
