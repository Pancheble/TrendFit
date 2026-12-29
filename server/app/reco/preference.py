"""칸별 취향 배치(ADR-0004). `python -m app.reco.preference`로 한 번 돌린다.

사람, 칸, 속성(색, 핏, 소재 등)마다 행동을 모아 값(navy, slim 등)의 점수를 낸다.

    점수 = (1 - 확신도) x 인기 + 확신도 x 내 선택
    확신도 = 근거 / (근거 + PRIOR_STRENGTH)
    내 선택 = (고른 쪽 근거 - 버린 쪽 근거) / 근거

- 인기는 그 칸의 랭킹 점수 중 그 값을 가진 상품의 몫(0~1)이다. 헤어는 랭킹이 없어 0이다.
- 근거는 행동의 세기를 더한 것이고, HALF_LIFE_DAYS마다 절반이 된다.
- 칸을 A에서 B로 바꾸고 남기면 둘이 다른 속성만 B는 고른 쪽, A는 버린 쪽이다.
- 같이 남아 있던 칸(kept)은 관심이 없어 안 건드린 것일 수 있어 쓰지 않는다.
- 모르는 속성과 지워진 상품은 추측하지 않고 건너뛴다.
- 사용자가 지운 근거는 처음부터 없던 것처럼 건너뛴다. 지운 뒤에 한 행동은 다시 센다.
"""

from collections import defaultdict
from collections.abc import Collection, Iterator, Mapping, Sequence
from datetime import UTC, date, datetime
from math import fsum
from typing import Any, NamedTuple
from uuid import UUID

from sqlalchemy import delete, insert, select, text, true
from sqlalchemy.orm import Session

import app.shop.models  # noqa: F401  명령으로 따로 돌 때도 users 외래 키를 알게 한다
from app.catalog.models import Product
from app.contract import Attributes, ProductKind
from app.db import get_engine
from app.reco.log import Slot
from app.reco.models import Action, ActionKind, Forgotten, Ranking, SlotPreference

# 정한 시작값이다. 가상 사용자 실험(#61)에서 바꿀 만한 차이가 없어 그대로 뒀다
# (docs/algorithms/validation/virtual-users.md)
STRENGTH = {
    ActionKind.VIEW: 0.25,  # 호기심일 수 있어 약하게 본다
    ActionKind.WISH: 1.0,
    ActionKind.CART_ADD: 1.5,
    ActionKind.PURCHASE: 2.0,
}
SWAP_STRENGTH = 1.0
HALF_LIFE_DAYS = 30
PRIOR_STRENGTH = 3.0  # 근거가 이만큼 쌓이면 인기와 내 선택이 반반이다

# 켜는 행동과 끄는 행동 → 신호
ON = {
    ActionKind.VIEW: ActionKind.VIEW,
    ActionKind.WISH: ActionKind.WISH,
    ActionKind.CART_ADD: ActionKind.CART_ADD,
    ActionKind.CART_CHANGE: ActionKind.CART_ADD,
    ActionKind.PURCHASE: ActionKind.PURCHASE,
}
OFF = {
    ActionKind.UNWISH: ActionKind.WISH,
    ActionKind.CART_REMOVE: ActionKind.CART_ADD,
    ActionKind.PURCHASE_CANCEL: ActionKind.PURCHASE,
}

SLOTS = {slot.value for slot in Slot}


class Settings(NamedTuple):
    """배치는 늘 기본값으로 돈다. 가상 사용자 실험만 하나씩 바꿔 넘긴다."""

    strength: Mapping[ActionKind, float] = STRENGTH
    swap_strength: float = SWAP_STRENGTH
    half_life_days: float = HALF_LIFE_DAYS  # inf면 시간 감쇠가 없다
    prior_strength: float = PRIOR_STRENGTH  # 0이면 확신도 없이 내 선택만 믿는다
    by_slot: bool = True  # False면 한 칸의 행동을 모든 칸의 근거로 쓴다


DEFAULTS = Settings()
Features = Mapping[str, frozenset[str]]  # 속성 → 값. 모르는 속성은 없다


class Taste(NamedTuple):
    score: float
    confidence: float


class Source(NamedTuple):
    """근거가 된 행동. 화면에 보이고, key로 지운다."""

    key: str  # product:<상품 ID>, swap:<swap_id>
    kind: ActionKind
    at: datetime
    after: str  # 고른 상품 ID나 헤어 스타일
    before: str | None = None  # 칸 바꾸기에서 버린 것


class Evidence(NamedTuple):
    weight: float
    chosen: frozenset[str]
    dropped: frozenset[str]
    source: Source


def features(attributes: Attributes) -> Features:
    a = attributes
    values: dict[str, Sequence[str]] = {
        "color": [a.color.name] if a.color else [],
        "fit": [a.fit] if a.fit else [],
        "pattern": [a.pattern] if a.pattern else [],
        "length": [a.length] if a.length else [],
        "material": a.materials,
        "mood": a.moods,
    }
    return {name: frozenset(map(str, found)) for name, found in values.items() if found}


def popularity(session: Session) -> dict[tuple[str, str], dict[str, float]]:
    """(칸, 속성) → 값마다 랭킹 점수에서 차지하는 몫."""
    total: defaultdict[tuple[str, str], int] = defaultdict(int)
    by_value: defaultdict[tuple[str, str], defaultdict[str, int]] = defaultdict(
        lambda: defaultdict(int)
    )
    for attributes, score in session.execute(
        select(Product.attributes, Ranking.score).join(
            Ranking, Ranking.product_id == Product.id
        )
    ):
        if attributes.category.value not in SLOTS:  # 스킨케어, 헤어케어는 칸이 없다
            continue
        for attribute, values in features(attributes).items():
            group = (str(attributes.category), attribute)
            total[group] += score
            for value in values:
                by_value[group][value] += score
    return {
        group: {value: score / total[group] for value, score in values.items()}
        for group, values in by_value.items()
    }


def decay(at: datetime, today: date, half_life_days: float) -> float:
    """날짜(UTC)로만 센다. 같은 날의 행동은 시각과 순서가 달라도 똑같다."""
    days = max(0, (today - at.astimezone(UTC).date()).days)
    return float(0.5 ** (days / half_life_days))


def forgotten_at(
    session: Session, users: Collection[UUID] | None = None
) -> dict[tuple[UUID, str], datetime]:
    """(사람, 근거) → 지운 때. users를 주면 그 사람들만 읽는다."""
    return {
        (row.user_id, row.source): row.forgotten_at
        for row in session.scalars(
            select(Forgotten).where(
                Forgotten.user_id.in_(users) if users is not None else true()
            )
        )
    }


def evidence(
    session: Session,
    today: date,
    settings: Settings = DEFAULTS,
    users: Collection[UUID] | None = None,
    with_forgotten: bool = False,
) -> Iterator[tuple[UUID, str, str, Evidence]]:
    """행동 원본을 (사람, 칸, 속성, 근거)로 바꾼다. users를 주면 그 사람들만 읽는다.

    with_forgotten이면 사용자가 지운 근거도 돌려준다.
    """
    forgotten = {} if with_forgotten else forgotten_at(session, users)

    def kept(user_id: UUID, key: str, at: datetime) -> bool:
        gone = forgotten.get((user_id, key))
        return gone is None or at > gone

    signals: dict[tuple[Any, ...], datetime] = {}  # 취소하지 않은 신호 → 마지막 때
    swaps: list[tuple[UUID, dict[str, Any], datetime]] = []
    not_taste: set[tuple[UUID, str]] = set()
    # ponytail: 원본 전체를 매번 읽는다. 느려지면 반감기의 몇 배보다 오래된 것을 자른다
    for user_id, product_id, kind, detail, at in session.execute(
        select(
            Action.user_id,
            Action.product_id,
            Action.kind,
            Action.detail,
            Action.created_at,
        )
        .where(Action.user_id.in_(users) if users is not None else true())
        .order_by(Action.id)
        .execution_options(yield_per=1000)
    ):
        if kind == ActionKind.SWAP:
            swaps.append((user_id, detail, at))
        elif kind in (ActionKind.ONLY_THIS_TIME, ActionKind.AWKWARD_REVERT):
            not_taste.add((user_id, detail["swap_id"]))
        elif signal := ON.get(kind) or OFF.get(kind):
            # 장바구니는 사이즈마다, 구매는 주문의 줄마다 따로 취소된다
            line = (detail.get("order_id"), detail.get("size"))
            key = (user_id, product_id, signal, *line)
            if kind in ON:
                signals[key] = at
            else:
                signals.pop(key, None)

    read = select(Product.id, Product.attributes).where(
        Product.kind != ProductKind.SYNTHETIC
    )
    if users is not None:
        # 몇 사람만 볼 때 상품을 모두 읽지 않는다
        touched = {product_id for _, product_id, *_ in signals}
        for _, detail, _ in swaps:
            if detail["slot"] != Slot.HAIR:
                touched |= {UUID(v) for v in (detail["before"], detail["after"]) if v}
        read = read.where(Product.id.in_(touched))
    products = {
        product_id: (str(attributes.category), features(attributes))
        for product_id, attributes in session.execute(read)
    }

    # 여러 번 눌러도 한 사람은 상품 하나에 가장 센 신호 하나만 센다
    strongest: dict[tuple[UUID, UUID], tuple[float, Source]] = {}
    for (user_id, product_id, signal, *_), at in signals.items():
        source = Source(f"product:{product_id}", signal, at, str(product_id))
        if not kept(user_id, source.key, at):
            continue
        pair = (user_id, product_id)
        weight = settings.strength[signal] * decay(at, today, settings.half_life_days)
        if pair not in strongest or weight > strongest[pair][0]:
            strongest[pair] = weight, source
    for (user_id, product_id), (weight, source) in strongest.items():
        slot, chosen = products.get(product_id, ("", {}))
        if slot in SLOTS:
            for attribute, values in chosen.items():
                found = Evidence(weight, values, frozenset(), source)
                yield user_id, slot, attribute, found

    def worn(slot: str, value: str) -> Features:
        if slot == Slot.HAIR:
            return {"style": frozenset({value})}
        return products.get(UUID(value), ("", {}))[1]

    for user_id, detail, at in swaps:
        swap = f"swap:{detail['swap_id']}"
        if (user_id, detail["swap_id"]) in not_taste or not kept(user_id, swap, at):
            continue
        slot, before = detail["slot"], detail["before"]
        # 품절이라 바꾼 것일 수 있어 버린 쪽을 싫어한 것으로 세지 않는다
        sold_out = detail.get("before_sold_out", False)
        source = Source(swap, ActionKind.SWAP, at, detail["after"], before)
        old = None if before is None else worn(slot, before)
        weight = settings.swap_strength * decay(at, today, settings.half_life_days)
        for attribute, new in worn(slot, detail["after"]).items():
            # 비어 있던 칸이면 비교할 것이 없어 고른 쪽만 있다
            gone = frozenset[str]() if old is None else old.get(attribute)
            if gone is None or gone == new:
                continue
            dropped = frozenset[str]() if sold_out else gone - new
            if not (new - gone or dropped):
                continue
            found = Evidence(weight, new - gone, dropped, source)
            yield user_id, slot, attribute, found


def learn(
    session: Session, today: date, settings: Settings = DEFAULTS
) -> dict[tuple[UUID, str, str, str], Taste]:
    """(사람, 칸, 속성, 값) → 점수와 확신도. 저장하지 않고 계산만 한다."""
    popular = popularity(session)
    groups: defaultdict[tuple[UUID, str, str], list[Evidence]] = defaultdict(list)
    for user_id, slot, attribute, found in evidence(session, today, settings):
        for target in (slot,) if settings.by_slot else SLOTS:
            groups[user_id, target, attribute].append(found)

    tastes = {}
    for (user_id, slot, attribute), items in groups.items():
        prior = popular.get((slot, attribute), {})
        # fsum은 더하는 순서가 달라도 값이 같다
        amount = fsum(e.weight for e in items)
        total = settings.prior_strength + amount
        for value in set(prior).union(*(e.chosen | e.dropped for e in items)):
            net = fsum(
                e.weight * ((value in e.chosen) - (value in e.dropped)) for e in items
            )
            tastes[user_id, slot, attribute, value] = Taste(
                # 위의 식에서 확신도를 약분한 것
                (settings.prior_strength * prior.get(value, 0.0) + net) / total,
                amount / total,
            )
    return tastes


def rebuild(session: Session, as_of: datetime | None = None) -> int:
    """취향을 다시 만들고 취향이 있는 사람 수를 돌려준다.

    as_of는 시간 감쇠의 기준 시각이다. 주지 않으면 지금이다.
    """
    # 손으로 돌린 것과 주기 실행이 겹치면 줄을 선다. 읽기는 막지 않는다
    session.execute(text("LOCK TABLE slot_preferences IN EXCLUSIVE MODE"))
    today = (as_of or datetime.now(UTC)).astimezone(UTC).date()
    rows = [
        {
            "user_id": user_id,
            "slot": slot,
            "attribute": attribute,
            "value": value,
            "score": taste.score,
            "confidence": taste.confidence,
        }
        for (user_id, slot, attribute, value), taste in learn(session, today).items()
    ]
    session.execute(delete(SlotPreference))
    if rows:
        session.execute(insert(SlotPreference), rows)
    session.commit()
    return len({row["user_id"] for row in rows})


def load(session: Session, user_id: UUID) -> dict[tuple[str, str, str], Taste]:
    """(칸, 속성, 값) → 점수와 확신도. 행동이 없는 칸과 속성은 인기 그대로, 확신도 0이다."""
    tastes = {
        (slot, attribute, value): Taste(share, 0.0)
        for (slot, attribute), shares in popularity(session).items()
        for value, share in shares.items()
    }
    for row in session.scalars(
        select(SlotPreference).where(SlotPreference.user_id == user_id)
    ):
        tastes[row.slot, row.attribute, row.value] = Taste(row.score, row.confidence)
    return tastes


if __name__ == "__main__":
    with Session(get_engine()) as session:
        print(f"취향 갱신: {rebuild(session)}명")
