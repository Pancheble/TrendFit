"""가상 사용자 실험(#61). 사람이 아니라 취향을 코드로 정해 둔 가상 사용자다.

    uv run python -m experiments.virtual_users
    uv run python -m experiments.virtual_users mixed  # 기록 없는 상품을 섞은 것(#111)

재는 방법과 결과는 docs/algorithms/validation/virtual-users.md에 있다. Docker로 시험용
PostgreSQL을 새로 띄우고 끝나면 지운다. 이미 있는 DB는 건드리지 않는다.

정답 취향(Person)은 이 파일에만 있다. 추천 코드(app.reco)에는 DB에 쌓은 행동과
상품만 간다.
"""

import json
import os
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import cached_property, partial
from heapq import nlargest
from math import ceil, inf, sqrt
from pathlib import Path
from random import Random
from statistics import fmean, pstdev, stdev
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, delete, insert, make_url, select, text
from sqlalchemy.orm import Session
from testcontainers.community.postgres import PostgresContainer

from app.catalog.models import Product, ProductSize
from app.catalog.virtual import build
from app.contract import Attributes, ProductKind
from app.db import get_engine
from app.reco import ranking
from app.reco.log import Slot, Swap
from app.reco.models import Action, ActionKind, Ranking
from app.reco.preference import (
    DEFAULTS,
    STRENGTH,
    Features,
    Settings,
    Taste,
    evidence,
    features,
    learn,
    popularity,
)
from app.shop.models import User
from experiments import charts

OUT = Path(__file__).parents[2] / "docs/algorithms/validation/virtual-users"

FINAL_SEEDS = range(1, 21)
TUNING_SEEDS = range(101, 111)
FIXED_SEEDS = range(201, 221)  # 고친 방법만 잰다. 고치기 전에 본 적 없는 난수다
MIXED_TUNING_SEEDS = range(301, 311)  # 기록 없는 상품을 섞은 실험(#111)만 쓴다
MIXED_FINAL_SEEDS = range(401, 421)
T95 = {20: 2.093, 10: 2.262}  # 난수 개수 → 95% 구간의 t 값
PEOPLE, CROWD, CROWD_ACTIONS = 20, 200, 10
CHECKPOINTS = (0, 1, 2, 5, 10, 20, 30, 40, 60)
TOP, RELEVANT = 3, 0.25
COLD = 1_000  # 칸마다 섞는 기록 없는 상품의 수
UNKNOWN = 0.3  # 그 상품의 속성을 하나씩 모를 확률

START = datetime(2026, 9, 1, 12, tzinfo=UTC)
DAYS_PER_ACTION = 1.5
DRIFT_AFTER = 30
MISTAKES = 0.3
SHOWN = 5  # 한 번에 보고 고르는 상품 수
OUTFIT_EVERY = 5
MIX = {
    ActionKind.VIEW: 0.40,
    ActionKind.SWAP: 0.30,
    ActionKind.WISH: 0.15,
    ActionKind.CART_ADD: 0.08,
    ActionKind.PURCHASE: 0.07,
}
NOISE = {
    ActionKind.VIEW: 1.5,
    ActionKind.SWAP: 0.7,
    ActionKind.WISH: 0.7,
    ActionKind.CART_ADD: 0.5,
    ActionKind.PURCHASE: 0.3,
}

SLOTS = (Slot.OUTER, Slot.TOP, Slot.BOTTOM, Slot.SHOES, Slot.LIP)
SWAP_SLOTS = (Slot.BOTTOM, Slot.LIP)  # 지금 앱에서 바꿀 수 있고 상품이 있는 칸

KINDS = {
    "slot": "칸마다 다름",
    "same": "모든 칸이 같음",
    "match": "어울림을 봄",
    "trend": "자기 취향이 거의 없음",
    "mistake": "실수가 많음",
    "drift": "도중에 바뀜",
}
METHODS = {
    "popular": "인기순",
    "sum": "행동 점수 합산",
    "outfit": "코디 전체 반영",
    "ours": "칸별 모델",
}
ABLATIONS = {
    "no_confidence": "확신도 빼기",
    "no_decay": "시간 감쇠 빼기",
    "no_slots": "칸 나누기 빼기",
}
SETTINGS = {
    "ours": DEFAULTS,
    "no_confidence": DEFAULTS._replace(prior_strength=0),
    "no_decay": DEFAULTS._replace(half_life_days=inf),
    "no_slots": DEFAULTS._replace(by_slot=False),
}
CANDIDATES = {
    **{f"인기의 무게 {n}": DEFAULTS._replace(prior_strength=n) for n in (1, 2, 5, 8, 12)},
    **{f"반감기 {n}일": DEFAULTS._replace(half_life_days=n) for n in (15, 60, 120)},
    **{f"칸 바꾸기의 세기 {n}": DEFAULTS._replace(swap_strength=n) for n in (0.5, 2)},
    "모든 세기 1": DEFAULTS._replace(strength=dict.fromkeys(STRENGTH, 1.0)),
}  # fmt: skip


@dataclass(frozen=True)
class Item:
    id: UUID
    slot: Slot
    size: str
    features: Features

    @cached_property
    def weights(self) -> list[tuple[str, str, float]]:
        """(속성, 값, 무게). 속성마다 평균하고, 값이 여럿이면 먼저 그 안에서 평균한다."""
        return [
            (name, value, 1 / len(self.features) / len(values))
            for name, values in sorted(self.features.items())
            for value in sorted(values)
        ]


Catalog = Mapping[Slot, Sequence[Item]]
Outfit = Mapping[Slot, Item]
Scores = Mapping[UUID, float]
Shares = Mapping[tuple[str, str], Mapping[str, float]]
Tastes = Mapping[tuple[str, str, str], Taste]  # (칸, 속성, 값) → 한 사람의 취향
Hits = dict[str, dict[str, list[float]]]  # 방법 → 종류 → 지점마다 맞힌 비율


def scaled(raw: Scores) -> dict[UUID, float]:
    mean, spread = fmean(raw.values()), pstdev(raw.values())
    return {key: (value - mean) / (spread or 1) for key, value in raw.items()}


def mixed(a: Scores, b: Scores, weight: float) -> dict[UUID, float]:
    return scaled({key: a[key] + weight * b[key] for key in a})


def random_taste(rng: Random, catalog: Catalog, *, same: bool = False) -> Scores:
    """속성과 값마다 좋고 싫음을 뽑아 상품마다의 마음에 드는 정도로 바꾼다."""
    likes: dict[tuple[str, ...], float] = {}

    def like(*key: str) -> float:
        if key not in likes:
            # 속성은 얼마나 중요한지(0~1), 값은 얼마나 좋은지
            likes[key] = rng.random() if len(key) == 2 else rng.gauss(0, 1)
        return likes[key]

    result: dict[UUID, float] = {}
    for slot, items in catalog.items():
        where = "모든 칸" if same else slot.value
        result |= scaled(
            {
                item.id: sum(
                    like(where, name)
                    * fmean(like(where, name, value) for value in sorted(values))
                    for name, values in item.features.items()
                )
                for item in items
            }
        )
    return result


def harmony(item: Item, worn: Outfit) -> float:
    """다른 칸과 색이 같거나 분위기가 겹치는 수."""
    return sum(
        bool(item.features.get(name, frozenset()) & other.features.get(name, set()))
        for slot, other in worn.items()
        if slot != item.slot
        for name in ("color", "mood")
    )


@dataclass
class Person:
    """가상 사용자 한 명과 그 정답 취향."""

    id: UUID
    kind: str
    rng: Random
    taste: Scores
    later: Scores  # 도중에 바뀐 뒤의 취향. 안 바뀌면 taste와 같다
    seen: Catalog  # 행동에 나오는 상품
    unseen: Catalog  # 재는 상품
    test_outfit: Outfit
    worn: dict[Slot, Item] = field(default_factory=dict)
    done: set[tuple[ActionKind, UUID]] = field(default_factory=set)

    def utility(self, items: Sequence[Item], worn: Outfit, after: int) -> Scores:
        """행동을 after번 한 뒤, worn을 입고 있을 때 마음에 드는 정도."""
        taste = self.later if after > DRIFT_AFTER else self.taste
        own = {item.id: taste[item.id] for item in items}
        if self.kind != "match":
            return own
        fit = scaled({item.id: harmony(item, worn) for item in items})
        return {key: (own[key] + fit[key]) / sqrt(2) for key in own}

    def favorite(self, items: Sequence[Item], noise: float, step: int) -> Item:
        found = self.utility(items, self.worn, step)
        return max(items, key=lambda item: found[item.id] + self.rng.gauss(0, noise))

    def act(self, step: int) -> dict[str, Any]:
        """step번째(1부터) 행동 하나를 log.py의 형식으로 만든다."""
        rng = self.rng
        if (step - 1) % OUTFIT_EVERY == 0:
            self.worn = {slot: rng.choice(items) for slot, items in self.seen.items()}
        kind = rng.choices(list(MIX), list(MIX.values()))[0]
        mistake = self.kind == "mistake" and rng.random() < MISTAKES
        if kind == ActionKind.SWAP:
            if swap := self.swap(step, mistake):
                return swap
            kind = ActionKind.VIEW

        slot = rng.choice(SLOTS)
        # 조회는 다른 날 또 할 수 있고, 찜이나 구매는 안 한 상품에서 고른다
        fresh = [i for i in self.seen[slot] if (kind, i.id) not in self.done]
        shown = rng.sample(fresh, min(SHOWN, len(fresh)))
        item = shown[0] if mistake else self.favorite(shown, NOISE[kind], step)
        if kind != ActionKind.VIEW:
            self.done.add((kind, item.id))
        detail: dict[str, Any] = {}
        if kind in (ActionKind.CART_ADD, ActionKind.PURCHASE):
            detail = {"size": item.size, "quantity": 1}
        if kind == ActionKind.PURCHASE:
            detail["order_id"] = str(uuid5(self.id, f"order:{step}"))
        return self.row(step, kind, item.id, detail)

    def swap(self, step: int, mistake: bool) -> dict[str, Any] | None:
        slot = self.rng.choice(SWAP_SLOTS)
        old = self.worn[slot]
        others = [item for item in self.seen[slot] if item != old]
        for _ in range(3):
            shown = self.rng.sample(others, SHOWN)
            noise = NOISE[ActionKind.SWAP]
            new = shown[0] if mistake else self.favorite(shown, noise, step)
            if not mistake and self.favorite([old, new], noise, step) == old:
                continue
            kept = {s: str(i.id) for s, i in self.worn.items() if s != slot}
            self.worn[slot] = new
            found = Swap(
                swap_id=uuid5(self.id, f"swap:{step}"),
                slot=slot,
                before=str(old.id),
                after=str(new.id),
                kept=kept,
            )
            detail = found.model_dump(mode="json")
            return self.row(step, ActionKind.SWAP, None, detail)
        return None

    def row(
        self, step: int, kind: ActionKind, product_id: UUID | None, detail: Any
    ) -> dict[str, Any]:
        return {
            "user_id": self.id,
            "kind": kind,
            "product_id": product_id,
            "detail": detail,
            "created_at": START + timedelta(days=DAYS_PER_ACTION * step),
        }


def make_person(
    seed: int, kind: str, number: int, catalog: Catalog, crowd: Scores
) -> Person:
    key = f"virtual-user:{seed}:{kind}:{number}"
    rng = Random(key)
    seen, unseen = {}, {}
    for slot, items in catalog.items():
        shuffled = rng.sample(items, len(items))
        seen[slot], unseen[slot] = (
            shuffled[: len(items) // 2],
            shuffled[len(items) // 2 :],
        )
    own = partial(random_taste, rng, catalog, same=kind == "same")
    if kind == "trend":
        taste = mixed(crowd, own(), 0.2)
    else:
        taste = mixed(own(), crowd, 0.5)
    return Person(
        id=uuid5(NAMESPACE_URL, key),
        kind=kind,
        rng=rng,
        taste=taste,
        later=mixed(own(), crowd, 0.5) if kind == "drift" else taste,
        seen=seen,
        unseen=unseen,
        test_outfit={slot: rng.choice(items) for slot, items in unseen.items()},
    )


def whole_outfit(row: dict[str, Any]) -> list[dict[str, Any]]:
    """코디 전체 반영. 칸 바꾸기 하나를 입고 있던 모든 칸을 고른 것으로 바꾼다."""
    if row["kind"] != ActionKind.SWAP:
        return [row]
    swap = row["detail"]
    return [
        {
            **row,
            "detail": {
                "swap_id": str(uuid5(UUID(swap["swap_id"]), slot)),
                "slot": slot,
                "before": None,
                "after": value,
                "kept": {},
            },
        }
        for slot, value in {**swap["kept"], swap["slot"]: swap["after"]}.items()
    ]


def liked(person: Person, after: int) -> set[UUID]:
    """재는 상품 중 칸마다 정답 취향의 상위 RELEVANT에 드는 것."""
    found: set[UUID] = set()
    for items in person.unseen.values():
        truth = person.utility(items, person.test_outfit, after)
        line = sorted(truth.values(), reverse=True)[ceil(len(items) * RELEVANT) - 1]
        found |= {key for key, value in truth.items() if value >= line}
    return found


def picked(person: Person, score: Callable[[Item], Any]) -> list[list[Item]]:
    """칸마다 재는 상품 중 위에서 TOP개."""
    return [nlargest(TOP, items, key=score) for items in person.unseen.values()]


def rate(picks: Sequence[Sequence[Item]], good: Callable[[UUID], bool]) -> float:
    return fmean(fmean(good(item.id) for item in best) for best in picks)


def product_score(item: Item, taste: Callable[[str, str], float]) -> float:
    total = sum(weight * taste(name, value) for name, value, weight in item.weights)
    return round(total, 9)  # 더한 순서 때문에 생긴 끝자리 차이로 동점을 가르지 않는다


def by_taste(
    item: Item,
    shares: Shares,
    ranks: Mapping[UUID, int],
    tastes: Tastes,
    popular: Scores | None = None,
) -> tuple[float, int, UUID]:
    """popular를 주면 고친 방법이다. 값의 몫이 있던 자리에 상품 자체의 인기를 넣는다."""
    slot = item.slot.value

    def taste(name: str, value: str) -> float:
        # preference.load와 같다. 행동이 없는 속성은 인기 그대로다
        share = shares.get((slot, name), {}).get(value, 0.0)
        mine = tastes.get((slot, name, value)) or Taste(share, 0.0)
        if popular is None:
            return mine.score
        return mine.score + (1 - mine.confidence) * (popular[item.id] - share)

    return product_score(item, taste), ranks.get(item.id, 0), item.id


def of_max(items: Sequence[Item], ranks: Mapping[UUID, int]) -> Scores:
    top = max(ranks.get(item.id, 0) for item in items)
    return {item.id: ranks.get(item.id, 0) / (top or 1) for item in items}


def of_rank(items: Sequence[Item], ranks: Mapping[UUID, int]) -> Scores:
    scores = [ranks.get(item.id, 0) for item in items]
    return {
        item.id: sum(other < ranks.get(item.id, 0) for other in scores) / len(items)
        for item in items
    }


def of_known(
    items: Sequence[Item],
    ranks: Mapping[UUID, int],
    floor: float = 0.0,
    unknown: float | None = None,
) -> Scores:
    """기록이 있는 상품끼리만 견준다. 자기보다 낮은 비율에 같은 점수의 반을 더한다.

    기록이 있으면 floor~1에 놓는다. 없으면 unknown이고, 주지 않으면 floor다.
    """
    counts = Counter(ranks[item.id] for item in items if item.id in ranks)
    share, below = {}, 0
    for score, count in sorted(counts.items()):
        share[score] = (below + count / 2) / counts.total()
        below += count
    return {
        item.id: floor + (1 - floor) * share[ranks[item.id]]
        if item.id in ranks
        else floor
        if unknown is None
        else unknown
        for item in items
    }


def by_middle(
    item: Item, score: Callable[[Item], Any], learned: set[str]
) -> tuple[float, int, UUID]:
    """기록 없는 상품이 가운데에 오는 방법. 근거가 없는 칸은 랭킹 순서로 둔다."""
    value, rank, key = score(item)
    return (value if item.slot.value in learned else 0.0), rank, key


def by_sum(
    item: Item,
    ranks: Mapping[UUID, int],
    summed: Mapping[tuple[UUID, str, str], float],
    who: UUID,
) -> tuple[float, int, UUID]:
    def taste(name: str, value: str) -> float:
        return summed.get((who, name, value), 0.0)

    return product_score(item, taste), ranks.get(item.id, 0), item.id


def prepare(session: Session) -> Catalog:
    """상품을 넣고 칸마다 나눠 돌려준다."""
    sellers, products = build()
    catalog = {
        slot: [
            Item(p.id, slot, p.sizes[0].size, features(p.attributes))
            for p in products
            if p.attributes.category == slot.value
        ]
        for slot in SLOTS
    }
    session.add_all(sellers)
    session.flush()
    session.add_all(products)
    session.commit()
    return catalog


def add_cold(session: Session, catalog: Catalog, seed: int, count: int) -> Catalog:
    """아무도 보지 않은 가격 없는 실제 상품을 칸마다 count개 흉내 내어 더한다.

    속성은 같은 칸의 가상 입점사 상품에서 하나씩 따로 뽑고, UNKNOWN의 확률로 비운다.
    """
    rng = Random(f"cold:{seed}")
    known: defaultdict[str, list[Attributes]] = defaultdict(list)
    for attributes in session.scalars(select(Product.attributes).order_by(Product.id)):
        known[attributes.category].append(attributes)
    mixed_in: dict[Slot, list[Item]] = {}
    for slot, items in catalog.items():
        products: list[Product] = []
        while len(products) < count:
            drawn = {
                name: getattr(rng.choice(known[slot.value]), name)
                for name in ("color", "fit", "pattern", "length", "materials", "moods")
                if rng.random() >= UNKNOWN
            }
            attributes = Attributes.model_validate({"category": slot.value, **drawn})
            if features(attributes):
                products.append(
                    Product(
                        id=uuid5(NAMESPACE_URL, f"cold:{seed}:{slot}:{len(products)}"),
                        kind=ProductKind.REAL,
                        name="기록 없는 상품",
                        attributes=attributes,
                        sizes=[ProductSize(size="F", position=0, stock=0)],
                    )
                )
        session.add_all(products)
        mixed_in[slot] = [
            *items,
            *(Item(p.id, slot, "F", features(p.attributes)) for p in products),
        ]
    session.commit()
    return mixed_in


def join(session: Session, ids: Sequence[UUID]) -> None:
    session.execute(
        insert(User),
        [{"id": i, "email": f"{i}@virtual.example", "password_hash": "-"} for i in ids],
    )


def simulate(
    session: Session,
    seed: int,
    settings: Mapping[str, Settings] = SETTINGS,
    *,
    baselines: bool = True,
    fixes: Sequence[str] = (),
    people: int = PEOPLE,
    checkpoints: Sequence[int] = CHECKPOINTS,
    cold: int | None = None,
) -> Hits:
    """난수 하나. 빈 DB에 상품, 인기, 가상 사용자를 넣고 지점마다 잰다.

    cold를 주면(#111) 기록 없는 상품을 칸마다 그만큼 섞고, 추천에서 기록 없는 상품이
    차지하는 비율도 함께 낸다.
    """
    shown = catalog = prepare(session)
    if cold:
        catalog = add_cold(session, catalog, seed, cold)
    crowd_taste = random_taste(Random(f"crowd:{seed}"), catalog)
    crowd = [make_person(seed, "crowd", n, catalog, crowd_taste) for n in range(CROWD)]
    for person in crowd:
        person.seen = shown  # 인기에는 섞은 상품만 빼고 모두 나온다
    persons = [
        make_person(seed, kind, n, catalog, crowd_taste)
        for kind in KINDS
        for n in range(people)
    ]
    join(session, [p.id for p in crowd + persons])

    session.execute(
        insert(Action),
        [p.act(step) for step in range(1, CROWD_ACTIONS + 1) for p in crowd],
    )
    ranking.rebuild(session)
    session.execute(delete(Action))
    session.commit()
    ranks = {row.product_id: row.score for row in session.scalars(select(Ranking))}
    shares: Shares = popularity(session)
    popular = {
        fix: {
            key: value
            for items in catalog.values()
            for key, value in (FIXES | KNOWN_FIXES)[fix](items, ranks).items()
        }
        for fix in fixes
    }

    found: defaultdict[tuple[str, str], list[list[float]]] = defaultdict(list)
    history: list[dict[str, Any]] = []
    done = 0
    for after in checkpoints:
        rows = [p.act(step) for step in range(done + 1, after + 1) for p in persons]
        done = after
        history += rows
        if rows:
            session.execute(insert(Action), rows)
        today = (START + timedelta(days=DAYS_PER_ACTION * after)).date()
        learned = {name: learn(session, today, s) for name, s in settings.items()}
        summed: defaultdict[tuple[UUID, str, str], float] = defaultdict(float)
        if baselines:
            for user_id, _, name, e in evidence(session, today):
                for value in e.chosen | e.dropped:
                    summed[user_id, name, value] += e.weight * (
                        (value in e.chosen) - (value in e.dropped)
                    )
            with session.begin_nested() as instead:  # 재고 나서 원래 행동으로 되돌린다
                session.execute(delete(Action))
                if rows:
                    whole = [new for row in history for new in whole_outfit(row)]
                    session.execute(insert(Action), whole)
                learned["outfit"] = learn(session, today)
                instead.rollback()

        mine: dict[str, defaultdict[UUID, dict[tuple[str, str, str], Taste]]] = {}
        for method, tastes in learned.items():
            mine[method] = defaultdict(dict)
            for (user_id, *key), taste in tastes.items():
                mine[method][user_id][key[0], key[1], key[2]] = taste

        rates: defaultdict[tuple[str, str], list[float]] = defaultdict(list)
        for person in persons:
            ways: dict[str, Callable[[Item], Any]] = {}
            for method, by_user in mine.items():
                score = partial(
                    by_taste, shares=shares, ranks=ranks, tastes=by_user[person.id]
                )
                ways[method] = score
                if method not in CANDIDATES:
                    for fix in fixes:
                        way: Callable[[Item], Any]
                        way = partial(score, popular=popular[fix])
                        if fix in MIDDLES:
                            slots = {slot for slot, _, _ in by_user[person.id]}
                            way = partial(by_middle, score=way, learned=slots)
                        ways[f"{method}+{fix}"] = way
            if baselines or cold is not None:
                ways["popular"] = lambda item: (ranks.get(item.id, 0), item.id)
            if baselines:
                ways["sum"] = partial(by_sum, ranks=ranks, summed=summed, who=person.id)
            answer = liked(person, after)
            for method, way in ways.items():
                picks = picked(person, way)
                rates[method, person.kind].append(rate(picks, answer.__contains__))
                if cold is not None:
                    unranked = rate(picks, lambda key: key not in ranks)
                    rates[method + NEW, person.kind].append(unranked)
        for way_and_kind, values in rates.items():
            found[way_and_kind].append(values)

    session.rollback()
    result: Hits = defaultdict(dict)
    for (method, kind), by_checkpoint in found.items():
        result[method][kind] = [round(fmean(v), 6) for v in by_checkpoint]
    return dict(result)


# 아래는 여러 난수로 돌리고 요약하는 부분이다


FIXES = {"최고 점수로 나누기": of_max, "낮은 상품의 비율": of_rank}
# 기록 없는 상품이 섞였을 때(#111). 앞은 늘 맨 아래에, 뒤는 기록 있는 상품 사이에 둔다
FLOORS = {f"바닥 {n}": partial(of_known, floor=n) for n in (0, 0.25, 0.5, 0.75)}
MIDDLES = {f"가운데 {n}": partial(of_known, unknown=n) for n in (0.25, 0.5, 0.75)}
KNOWN_FIXES = FLOORS | MIDDLES
NOW, SIMPLEST = "낮은 상품의 비율", "바닥 0"
NEW = "의 기록 없는 상품"  # 추천에서 기록 없는 상품이 차지하는 비율


def run_seed(
    url: str,
    settings: Mapping[str, Settings],
    baselines: bool,
    fixes: Sequence[str],
    seed: int,
    cold: int | None = None,
) -> Hits:
    """난수마다 DB를 따로 쓴다."""
    name = f"seed_{seed}" if cold is None else f"seed_{seed}_{cold}"
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name} TEMPLATE blank"))
    engine.dispose()
    engine = create_engine(make_url(url).set(database=name))
    with Session(engine) as session:
        hits = simulate(
            session, seed, settings, baselines=baselines, fixes=fixes, cold=cold
        )
    engine.dispose()
    return hits


@dataclass(frozen=True)
class Estimate:
    """난수들의 평균과 95% 구간의 반쪽 폭. 단위는 %p."""

    mean: float
    half: float

    @property
    def verdict(self) -> str:
        if abs(self.mean) <= self.half:
            return "차이 없음"
        return "높음" if self.mean > 0 else "낮음"


def estimate(values: Sequence[float]) -> Estimate:
    half = T95[len(values)] * stdev(values) / sqrt(len(values))
    return Estimate(100 * fmean(values), 100 * half)


def at(run: Hits, method: str, kinds: Sequence[str], points: Sequence[int]) -> float:
    return fmean(run[method][kind][point] for kind in kinds for point in points)


ALL = tuple(KINDS)
AFTER_FIRST = range(1, len(CHECKPOINTS))


def gap(
    runs: Sequence[Hits],
    a: str,
    b: str,
    kinds: Sequence[str] = ALL,
    points: Sequence[int] = AFTER_FIRST,
) -> Estimate:
    """같은 난수끼리 뺀 a - b."""
    return estimate([at(r, a, kinds, points) - at(r, b, kinds, points) for r in runs])


def first_win(runs: Sequence[Hits], method: str, kinds: Sequence[str]) -> str:
    """인기순보다 확실히 높고 그 뒤로도 그런 첫 지점."""
    answer = "60번까지 없음"
    for point in reversed(AFTER_FIRST):
        if gap(runs, method, "popular", kinds, [point]).verdict != "높음":
            break
        answer = f"{CHECKPOINTS[point]}번"
    return answer


def table(head: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines) + "\n"


def report(
    final: Sequence[Hits],
    tuning: Sequence[Hits],
    best: str,
    fixed: Sequence[Hits],
    fix: str,
) -> str:
    def level(
        method: str,
        kinds: Sequence[str],
        points: Sequence[int],
        runs: Sequence[Hits] = final,
    ) -> str:
        found = estimate([at(run, method, kinds, points) for run in runs])
        return f"{found.mean:.1f}% ±{found.half:.1f}"

    def versus(
        runs: Sequence[Hits],
        a: str,
        b: str,
        kinds: Sequence[str],
        points: Sequence[int] = AFTER_FIRST,
    ) -> str:
        found = gap(runs, a, b, kinds, points)
        return f"{found.mean:+.1f} ±{found.half:.1f} {found.verdict}"

    after_fix = ["popular", "sum", f"outfit+{fix}", "ours", f"ours+{fix}"]
    groups = [
        *((name, [kind]) for kind, name in KINDS.items()),
        ("여섯 종류 평균", ALL),
    ]
    parts = [
        "가상 사용자의 맞힌 비율(1~60번 평균)",
        table(
            ["가상 사용자", *METHODS.values()],
            [[n, *(level(m, k, AFTER_FIRST) for m in METHODS)] for n, k in groups],
        ),
        "칸별 모델에서 다른 방법을 뺀 차이(%p, 가상 사용자)",
        table(
            ["가상 사용자", *(f"- {METHODS[m]}" for m in METHODS if m != "ours")],
            [
                [n, *(versus(final, "ours", m, k) for m in METHODS if m != "ours")]
                for n, k in groups
            ],
        ),
        "행동 수마다 칸별 모델의 맞힌 비율(가상 사용자)",
        table(
            ["가상 사용자", *(f"{c}번" for c in CHECKPOINTS)],
            [
                [n, *(level("ours", k, [p]) for p in range(len(CHECKPOINTS)))]
                for n, k in groups
            ],
        ),
        "인기순을 확실히 넘은 첫 지점(가상 사용자)",
        table(
            ["가상 사용자", *(METHODS[m] for m in METHODS if m != "popular")],
            [
                [n, *(first_win(final, m, [k]) for m in METHODS if m != "popular")]
                for k, n in KINDS.items()
            ],
        ),
        "하나씩 뺐을 때의 변화(%p, 뺀 것 - 칸별 모델, 가상 사용자)",
        table(
            ["가상 사용자", *ABLATIONS.values()],
            [[n, *(versus(final, a, "ours", k) for a in ABLATIONS)] for n, k in groups],
        ),
        "시작값 후보(%p, 후보 - 지금 값, 고르는 난수의 여섯 종류 평균, 가상 사용자)",
        table(
            ["바꾼 값", "차이"],
            [[c, versus(tuning, c, "ours", ALL)] for c in CANDIDATES],
        ),
    ]
    parts += [
        f"고르는 난수에서 가장 높은 후보: {best}. 마지막 난수의 종류별 차이(가상 사용자)",
        table(
            ["가상 사용자", best],
            [[n, versus(final, best, "ours", k)] for n, k in groups],
        ),
        "인기를 상품 자체의 인기로 고친 방법(%p, 고르는 난수의 여섯 종류 평균, 가상 사용자)",
        table(
            ["상품의 인기", "고친 칸별 모델 - 칸별 모델"],
            [[f, versus(tuning, f"ours+{f}", "ours", ALL)] for f in FIXES],
        ),
        f"고치기 전후의 맞힌 비율({fix}, 새 난수, 1~60번 평균, 가상 사용자)",
        table(
            ["가상 사용자", "인기순", "행동 점수 합산", "고친 코디 전체 반영"]
            + ["고치기 전 칸별 모델", "고친 칸별 모델"],
            [
                [n, *(level(m, k, AFTER_FIRST, fixed) for m in after_fix)]
                for n, k in groups
            ],
        ),
        "고친 칸별 모델에서 다른 방법을 뺀 차이(%p, 새 난수, 가상 사용자)",
        table(
            ["가상 사용자", "- 인기순", "- 행동 점수 합산", "- 고친 코디 전체 반영"]
            + ["- 고치기 전 칸별 모델"],
            [
                [n, *(versus(fixed, after_fix[-1], m, k) for m in after_fix[:-1])]
                for n, k in groups
            ],
        ),
        "행동 수마다 고친 칸별 모델의 맞힌 비율(새 난수, 가상 사용자)",
        table(
            ["가상 사용자", *(f"{c}번" for c in CHECKPOINTS), "인기순을 넘은 첫 지점"],
            [
                [
                    n,
                    *(
                        level(after_fix[-1], k, [p], fixed)
                        for p in range(len(CHECKPOINTS))
                    ),
                    first_win(fixed, after_fix[-1], k),
                ]
                for n, k in groups
            ],
        ),
        "행동 수마다 고친 칸별 모델 - 인기순(%p, 새 난수, 가상 사용자)",
        table(
            ["가상 사용자", *(f"{c}번" for c in CHECKPOINTS[1:])],
            [
                [
                    n,
                    *(
                        versus(fixed, after_fix[-1], "popular", k, [p])
                        for p in AFTER_FIRST
                    ),
                ]
                for n, k in groups
            ],
        ),
        "고친 칸별 모델에서 하나씩 뺐을 때(%p, 뺀 것 - 고친 칸별 모델, 새 난수, 가상 사용자)",
        table(
            ["가상 사용자", *ABLATIONS.values()],
            [
                [n, *(versus(fixed, f"{a}+{fix}", after_fix[-1], k) for a in ABLATIONS)]
                for n, k in groups
            ],
        ),
    ]
    return "\n".join(parts)


def draw(final: Sequence[Hits], fixed: Sequence[Hits], fix: str) -> None:
    people = "사람이 아니라 가상 사용자"

    def curves(
        file: str, title: str, runs: Sequence[Hits], ways: Sequence[str]
    ) -> None:
        def line(method: str, kind: str) -> list[charts.Point]:
            found = (
                estimate([run[method][kind][p] for run in runs])
                for p in range(len(CHECKPOINTS))
            )
            return [charts.Point(e.mean, e.half) for e in found]

        panels = {
            name: [line(method, kind) for method in ways]
            for kind, name in KINDS.items()
        }
        names = [
            ("고친 " if "+" in way else "") + METHODS[way.split("+")[0]] for way in ways
        ]
        drawn = charts.curves(f"{title} ({people})", CHECKPOINTS, names, panels)
        (OUT / file).write_text(drawn, encoding="utf-8")

    def gaps(file: str, title: str, runs: Sequence[Hits], suffix: str) -> None:
        panels = {}
        for method, name in ABLATIONS.items():
            found = [gap(runs, method + suffix, "ours" + suffix, [k]) for k in KINDS]
            panels[name] = [charts.Point(e.mean, e.half) for e in found]
        drawn = charts.gaps(f"{title} ({people})", list(KINDS.values()), panels)
        (OUT / file).write_text(drawn, encoding="utf-8")

    curves("curves.svg", "행동 수에 따라 취향을 맞힌 비율", final, list(METHODS))
    ways = ["popular", "sum", f"outfit+{fix}", f"ours+{fix}"]
    curves("curves-fixed.svg", "고친 뒤 취향을 맞힌 비율", fixed, ways)
    gaps("ablation.svg", "하나씩 뺐을 때 맞힌 비율의 변화", final, "")
    gaps("ablation-fixed.svg", "고친 뒤 하나씩 뺐을 때의 변화", fixed, f"+{fix}")


def choose_fix(tuning: Sequence[Hits]) -> str:
    """가장 높은 후보. 바닥 0보다 1%p 이상 확실히 높지 않으면 바닥 0을 쓴다."""

    def ahead(fix: str) -> Estimate:
        return gap(tuning, f"ours+{fix}", f"ours+{SIMPLEST}")

    best = max(KNOWN_FIXES, key=lambda fix: ahead(fix).mean)
    found = ahead(best)
    return best if found.mean >= 1 and found.verdict == "높음" else SIMPLEST


def mixed_report(
    tuning: Sequence[Hits], fix: str, final: Mapping[str, Sequence[Hits]]
) -> str:
    groups = [*((n, [k]) for k, n in KINDS.items()), ("여섯 종류 평균", ALL)]
    now, new = f"ours+{NOW}", f"ours+{fix}"
    ways = {"popular": "인기순", now: "지금 방법", new: "고친 방법"}

    def level(runs: Sequence[Hits], way: str, kinds: Sequence[str]) -> str:
        found = estimate([at(run, way, kinds, AFTER_FIRST) for run in runs])
        return f"{found.mean:.1f}% ±{found.half:.1f}"

    def versus(
        runs: Sequence[Hits],
        a: str,
        b: str,
        kinds: Sequence[str] = ALL,
        points: Sequence[int] = AFTER_FIRST,
    ) -> str:
        found = gap(runs, a, b, kinds, points)
        return f"{found.mean:+.1f} ±{found.half:.1f} {found.verdict}"

    parts = [
        "후보(고르는 난수, 섞은 경우, 여섯 종류 평균, 가상 사용자)",
        table(
            ["후보", "맞힌 비율", "- 지금 방법", f"- {SIMPLEST}", "기록 없는 상품"],
            [
                [
                    name,
                    level(tuning, f"ours+{name}", ALL),
                    versus(tuning, f"ours+{name}", now),
                    versus(tuning, f"ours+{name}", f"ours+{SIMPLEST}"),
                    level(tuning, f"ours+{name}{NEW}", ALL),
                ]
                for name in (NOW, *KNOWN_FIXES)
            ],
        ),
        f"고른 후보: {fix}\n",
    ]
    for name, runs in final.items():
        parts += [
            f"{name}: 맞힌 비율(1~60번 평균, 가상 사용자)",
            table(
                ["가상 사용자", *ways.values(), "고친 - 인기순", "고친 - 지금"],
                [
                    [
                        n,
                        *(level(runs, way, k) for way in ways),
                        versus(runs, new, "popular", k),
                        versus(runs, new, now, k),
                    ]
                    for n, k in groups
                ],
            ),
            f"{name}: 행동 수마다(%p, 여섯 종류 평균, 가상 사용자)",
            table(
                ["차이", *(f"{c}번" for c in CHECKPOINTS)],
                [
                    [n, *(versus(runs, new, b, ALL, [p]) for p in (0, *AFTER_FIRST))]
                    for n, b in (("고친 - 인기순", "popular"), ("고친 - 지금", now))
                ],
            ),
            f"{name}: 추천에서 기록 없는 상품이 차지하는 비율(가상 사용자)",
            table([*ways.values()], [[level(runs, way + NEW, ALL) for way in ways]]),
        ]
    return "\n".join(parts)


def run_mixed(pool: ProcessPoolExecutor, url: str) -> None:
    """기록 없는 상품을 섞은 경우와 섞지 않은 경우(#111)."""

    def run(fixes: Sequence[str], seeds: Sequence[int], cold: int) -> list[Hits]:
        one = partial(run_seed, url, {"ours": DEFAULTS}, False, fixes, cold=cold)
        return list(pool.map(one, seeds))

    # 고르는 난수에서 후보 하나를 정한 뒤에 마지막 난수를 돌린다
    tuning = run((NOW, *KNOWN_FIXES), MIXED_TUNING_SEEDS, COLD)
    fix = choose_fix(tuning)
    final = {
        name: run((NOW, fix), MIXED_FINAL_SEEDS, cold)
        for name, cold in (("섞은 경우", COLD), ("가상 입점사 상품만", 0))
    }
    saved = {
        "주의": "사람이 아니라 가상 사용자의 결과다",
        "행동 수": CHECKPOINTS,
        "고르는 난수": dict(zip(MIXED_TUNING_SEEDS, tuning, strict=True)),
        "고른 후보": fix,
        **{n: dict(zip(MIXED_FINAL_SEEDS, r, strict=True)) for n, r in final.items()},
    }
    (OUT / "results-mixed.json").write_text(
        json.dumps(saved, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    print(mixed_report(tuning, fix, final))


def main() -> None:
    with PostgresContainer("postgres:18", driver="psycopg") as postgres:
        url = postgres.get_connection_url()
        engine = create_engine(url, isolation_level="AUTOCOMMIT")
        with engine.connect() as connection:
            connection.execute(text("CREATE DATABASE blank"))
        engine.dispose()
        blank = make_url(url).set(database="blank")
        os.environ["DATABASE_URL"] = blank.render_as_string(hide_password=False)
        command.upgrade(Config(Path(__file__).parents[1] / "alembic.ini"), "head")
        get_engine().dispose()  # 연결이 남아 있으면 이 DB를 본떠 만들 수 없다
        workers = max(1, min(6, (os.cpu_count() or 2) // 2))
        with ProcessPoolExecutor(workers) as pool:
            if sys.argv[1:] == ["mixed"]:
                run_mixed(pool, url)
                return
            # 고르는 난수에서 후보 하나를 정한 뒤에 마지막 난수를 돌린다
            tried = {"ours": DEFAULTS, **CANDIDATES}
            tuning = list(
                pool.map(
                    partial(run_seed, url, tried, False, tuple(FIXES)), TUNING_SEEDS
                )
            )
            best = max(CANDIDATES, key=lambda c: gap(tuning, c, "ours").mean)
            chosen = {**SETTINGS, best: CANDIDATES[best]}
            final = list(
                pool.map(partial(run_seed, url, chosen, True, ()), FINAL_SEEDS)
            )
            fix = max(FIXES, key=lambda f: gap(tuning, f"ours+{f}", "ours").mean)
            fixed = list(
                pool.map(partial(run_seed, url, SETTINGS, True, (fix,)), FIXED_SEEDS)
            )

    OUT.mkdir(exist_ok=True)
    saved = {
        "주의": "사람이 아니라 가상 사용자의 결과다",
        "행동 수": CHECKPOINTS,
        "고르는 난수": dict(zip(TUNING_SEEDS, tuning, strict=True)),
        "마지막 난수": dict(zip(FINAL_SEEDS, final, strict=True)),
        "고친 방법의 난수": dict(zip(FIXED_SEEDS, fixed, strict=True)),
    }
    (OUT / "results.json").write_text(
        json.dumps(saved, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    draw(final, fixed, fix)
    print(report(final, tuning, best, fixed, fix))


if __name__ == "__main__":
    main()
