"""개인화 홈 배치(ADR-0003, ADR-0004). `python -m app.reco.home`으로 취향과 홈을 차례로 만든다.

상품 점수 = 속성마다 (PRIOR_STRENGTH x 상품의 인기 + 고른 근거 - 버린 근거)
                     / (PRIOR_STRENGTH + 근거) 를 평균한 것

- 칸별 취향(preference.py)과 같은 식인데, 인기 자리에 속성 값의 몫 대신 상품 자체의
  인기를 넣는다. 가상 사용자 실험에서 이렇게 해야 인기순보다 나았다
  (docs/validation/virtual-users.md).
- 상품의 인기(0~1)는 같은 칸의 랭킹 기록이 있는 상품끼리만 견준다. 기록이 없으면 0이다.
  그래서 실제 상품이 많이 섞여도 기록이 있는 상품끼리의 인기 차이가 남는다.
- 점수는 같은 칸의 상품끼리만 견준다. 근거가 없는 칸은 인기 점수가 그대로 남아서, 칸을
  섞어 줄 세우면 아무 기록도 없는 칸이 앞에 온다. 그래서 근거가 많은 칸부터 하나씩
  번갈아 놓는다.
- 점수가 근거마다의 몫으로 정확히 나뉘어서, 화면의 근거가 곧 순위에 쓰인 값이다.
- 이미 산 상품과 지금 찜해 둔 상품은 뺀다. 산 옷과 비슷한 옷은 점수를 깎는다.
  화장품은 비슷한 것을 다시 사니 깎지 않는다.
- 성별과 출처(app.catalog.audience)로 먼저 거른다. 추천받을 옷을 고르지 않았으면
  성별로는 거르지 않는다.
- 저장한 재킷에 맞춘 셔츠와 하의(jacket.py)를 옷 탭의 맨 앞에 놓는다. 그 뒤는 위의 점수
  순서다. LLM이 순서를 바꿔도 이 상품들은 앞에 남는다.
- 저장, 찜, 구매가 있던 사람만 다시 만든다. 본 것만으로는 홈이 바뀌지 않는다.
- 점수 순서로 먼저 저장한 뒤 LLM(llm.py)에 순서와 이유를 물어 바꾼다. 늦거나 실패하면
  점수 순서가 그대로 남는다. 묻는 동안에는 표를 잠그지 않는다.
"""

from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from itertools import zip_longest
from math import fsum
from random import Random
from types import MappingProxyType
from typing import Any, NamedTuple
from uuid import UUID

from sqlalchemy import delete, func, select, text, union, update
from sqlalchemy.orm import Session, selectinload

from app.catalog.audience import Cell, allowed
from app.catalog.models import Product, visible
from app.contract import Category
from app.db import get_engine
from app.outfit.models import OutfitSave
from app.reco import llm, preference
from app.reco.jacket import Jacket, jackets, match
from app.reco.models import (
    Action,
    ActionKind,
    Home,
    HomeItem,
    HomeOrder,
    Ranking,
)
from app.reco.preference import (
    PRIOR_STRENGTH,
    Features,
    Source,
    evidence,
    features,
    forgotten_at,
)
from app.reco.ranking import popularity
from app.shop.models import User, WishlistItem


class Tab(StrEnum):
    """홈의 개인화 구역. 헤어는 추천하지 않는다."""

    CLOTHES = "clothes"
    MAKEUP = "makeup"


TABS = {
    Tab.CLOTHES: (
        Category.OUTER,
        Category.TOP,
        Category.BOTTOM,
        Category.DRESS,
        Category.SHOES,
        Category.BAG,
    ),
    Tab.MAKEUP: (Category.LIP,),
}
# 아래 넷은 재지 않고 정한 시작값이다
KEEP = 30  # LLM에 넘기는 후보 수. 화면에는 앞의 28개까지 나온다
CLUES = 30  # LLM에 넘기는 행동 수. 센 것부터 넘긴다
OWNED_PENALTY = 0.5  # 산 옷과 속성이 모두 같으면 이만큼 깎는다
MAX_REASONS = 2

# 홈을 다시 만들게 하는 행동. 입어 보기에서 남긴 것(swap)이 저장이다
TRIGGERS = (
    ActionKind.WISH,
    ActionKind.UNWISH,
    ActionKind.SWAP,
    ActionKind.PURCHASE,
    ActionKind.PURCHASE_CANCEL,
)
# 배치가 읽는 순간 아직 commit되지 않은 행동을 놓치지 않게 조금 겹쳐 본다
OVERLAP = timedelta(minutes=1)


class Item(NamedTuple):
    id: UUID
    category: Category
    features: Features
    popular: float
    rank: int  # 랭킹 점수
    priced: bool  # 가격 정보가 없으면 살 수 없다
    cell: Cell  # 누구에게 추천할지 정할 때 보는 것


class Memory(NamedTuple):
    """한 사람의 (칸, 속성)별 근거."""

    total: dict[tuple[str, str], float]
    # (칸, 속성, 값) → 근거마다 더하거나 뺀 세기
    by_value: dict[tuple[str, str, str], dict[Source, float]]


EMPTY = Memory({}, {})


def catalog(session: Session) -> list[Item]:
    """추천할 상품과 그 인기. 품절은 빼고, 가격이나 재고를 모르는 실제 상품은 넣는다."""
    ranks = {row.product_id: row.score for row in session.scalars(select(Ranking))}
    products = session.scalars(
        select(Product).where(visible()).options(selectinload(Product.sizes))
    ).all()
    popular = popularity(
        (product.id, product.attributes.category, ranks[product.id])
        for product in products
        if product.id in ranks
    )
    return [
        Item(
            product.id,
            product.attributes.category,
            features(product.attributes),
            popular.get(product.id, 0.0),
            ranks.get(product.id, 0),
            product.price is not None,
            Cell(
                product.attributes.category,
                product.gender,
                product.kind,
                product.price is not None,
            ),
        )
        for product in products
        if product.price is None or not product.sold_out
    ]


def remember(session: Session, users: set[UUID], today: date) -> dict[UUID, Memory]:
    memories: defaultdict[UUID, Memory] = defaultdict(lambda: Memory({}, {}))
    for user_id, slot, attribute, found in evidence(session, today, users=users):
        total, by_value = memories[user_id]
        group = (slot, attribute)
        total[group] = total.get(group, 0.0) + found.weight
        for value in found.chosen | found.dropped:
            sign = 1 if value in found.chosen else -1
            shares = by_value.setdefault((slot, attribute, value), {})
            shares[found.source] = shares.get(found.source, 0.0) + sign * found.weight
    return dict(memories)


def owned(
    session: Session, users: Collection[UUID], with_forgotten: bool = False
) -> dict[UUID, dict[UUID, datetime]]:
    """사람마다 취소하지 않은 구매의 상품과 마지막으로 산 때.

    사용자가 가진 상품에서 지운 것은 빼고, 지운 뒤에 다시 산 것은 다시 넣는다.
    with_forgotten이면 지운 것도 돌려준다.
    """
    lines: dict[tuple[Any, ...], datetime] = {}  # 주문의 줄마다 따로 취소된다
    for user_id, product_id, kind, detail, at in session.execute(
        select(
            Action.user_id,
            Action.product_id,
            Action.kind,
            Action.detail,
            Action.created_at,
        )
        .where(
            Action.user_id.in_(users),
            Action.kind.in_((ActionKind.PURCHASE, ActionKind.PURCHASE_CANCEL)),
        )
        .order_by(Action.id)
    ):
        line = (user_id, product_id, detail.get("order_id"), detail.get("size"))
        if kind == ActionKind.PURCHASE:
            lines[line] = at
        else:
            lines.pop(line, None)
    forgotten = {} if with_forgotten else forgotten_at(session, users)
    found: defaultdict[UUID, dict[UUID, datetime]] = defaultdict(dict)
    for (user_id, product_id, *_), at in lines.items():
        gone = forgotten.get((user_id, f"owned:{product_id}"))
        if gone is None or at > gone:
            found[user_id][product_id] = max(at, found[user_id].get(product_id, at))
    return found


def wished(session: Session, users: Collection[UUID]) -> dict[UUID, set[UUID]]:
    """사람마다 지금 찜해 둔 상품."""
    found: defaultdict[UUID, set[UUID]] = defaultdict(set)
    for user_id, product_id in session.execute(
        select(WishlistItem.user_id, WishlistItem.product_id).where(
            WishlistItem.user_id.in_(users)
        )
    ):
        found[user_id].add(product_id)
    return found


def excluded(session: Session, users: Collection[UUID]) -> dict[UUID, set[UUID]]:
    """사람마다 추천하지 않을 상품. 이미 산 것과 지금 찜해 둔 것이다.

    배치가 만든 추천과, 인기순으로 채우는 추천(router.py)이 함께 쓴다.
    """
    bought, wishes = owned(session, users), wished(session, users)
    return {
        user_id: bought.get(user_id, {}).keys() | wishes.get(user_id, set())
        for user_id in users
    }


def shares_of(item: Item, memory: Memory) -> dict[Source, float]:
    """이 상품의 점수에 근거마다 더하거나 뺀 값. 합하면 개인화 몫 전체다."""
    parts: defaultdict[Source, list[float]] = defaultdict(list)
    for attribute, values in item.features.items():
        group = (item.category.value, attribute)
        total = PRIOR_STRENGTH + memory.total.get(group, 0.0)
        weight = 1 / (len(item.features) * len(values) * total)
        for value in values:
            for source, amount in memory.by_value.get((*group, value), {}).items():
                parts[source].append(weight * amount)
    return {source: fsum(amounts) for source, amounts in parts.items()}


def score(item: Item, memory: Memory) -> float:
    if not item.features:
        return item.popular
    popular = fsum(
        PRIOR_STRENGTH
        / (PRIOR_STRENGTH + memory.total.get((item.category.value, name), 0.0))
        for name in item.features
    ) * (item.popular / len(item.features))
    # 더한 순서 때문에 생긴 끝자리 차이로 동점을 가르지 않는다
    return round(fsum([popular, *shares_of(item, memory).values()]), 9)


def similarity(one: Features, other: Features) -> float:
    """속성마다 겹치는 값의 비율을 평균한 것(0~1). 한쪽만 아는 속성은 다르다고 본다."""
    names = one.keys() | other.keys()
    same = [
        len(one[name] & other[name]) / len(one[name] | other[name])
        for name in one.keys() & other.keys()
    ]
    return fsum(same) / len(names) if names else 0.0


def reasons(
    item: Item,
    memory: Memory,
    picked: Sequence[Source] = (),
    jacket: Jacket | None = None,
) -> list[dict[str, Any]]:
    """점수를 올린 근거를 큰 것부터. 없으면 인기 덕분에 나온 상품이다.

    LLM이 고른 근거(picked)가 있으면 그것을 쓴다. 이 상품의 점수를 올리지 않은 것은
    사실이 아니니 버리고, 남는 것이 없으면 점수대로 고른다.
    재킷에 맞춰 고른 상품이면 그 재킷을 맨 앞에 말한다.
    """
    raised = {s: amount for s, amount in shares_of(item, memory).items() if amount > 0}
    best = [source for source in picked if source in raised] or sorted(
        raised, key=lambda source: (-raised[source], source.key)
    )
    fitted = [jacket.reason()] if jacket else []
    raised_by = [
        {
            "source": source.key,
            "kind": source.kind.value,
            "after": source.after,
            "before": source.before,
            # 이 상품이 그 근거와 같은 속성
            "attributes": sorted(
                name
                for name, values in item.features.items()
                if any(
                    memory.by_value.get((item.category.value, name, value), {}).get(
                        source, 0.0
                    )
                    > 0
                    for value in values
                )
            ),
        }
        for source in best[: MAX_REASONS - len(fitted)]
    ]
    return [*fitted, *raised_by]


def like_owned(
    item: Item, tab: Tab, mine_by_category: Mapping[Category, Sequence[Features]]
) -> float:
    """이미 산 옷과 가장 비슷한 정도(0~1). 화장품은 보지 않는다."""
    if tab is not Tab.CLOTHES:
        return 0.0
    alike = (
        similarity(item.features, had)
        for had in mine_by_category.get(item.category, ())
    )
    return max(alike, default=0.0)


def choose(
    items: Sequence[Item],
    tab: Tab,
    memory: Memory,
    skip: Collection[UUID],
    mine_by_category: Mapping[Category, Sequence[Features]],
) -> list[Item]:
    def final(item: Item) -> float:
        alike = like_owned(item, tab, mine_by_category)
        return score(item, memory) - OWNED_PENALTY * alike

    def interest(category: Category) -> float:
        """이 칸에 쌓인 근거의 세기."""
        return max(
            (amount for (slot, _), amount in memory.total.items() if slot == category),
            default=0.0,
        )

    by_category = [
        sorted(
            (i for i in items if i.category == category and i.id not in skip),
            key=lambda i: (-final(i), -i.rank, not i.priced, i.id),
        )
        for category in sorted(TABS[tab], key=interest, reverse=True)
    ]
    turns = zip_longest(*by_category)
    return [item for turn in turns for item in turn if item is not None][:KEEP]


class Shortlist(NamedTuple):
    """한 사람의 한 탭에서 점수로 줄인 후보. LLM에 물어볼 것이다."""

    user_id: UUID
    tab: Tab
    items: list[Item]  # 재킷에 맞춘 것, 그 뒤는 점수 순서
    memory: Memory
    mine_by_category: Mapping[Category, Sequence[Features]]
    fitted: Mapping[UUID, Jacket] = MappingProxyType({})  # 재킷에 맞춘 상품


def clues_of(tab: Tab, memory: Memory) -> dict[Source, llm.Clue]:
    """이 탭의 칸에서 한 행동을 센 것부터. 누구의 것인지와 때는 넣지 않는다."""
    found: dict[Source, llm.Clue] = {}
    for (slot, attribute, value), shares in sorted(memory.by_value.items()):
        if slot not in TABS[tab]:
            continue
        for source, amount in shares.items():
            clue = found.setdefault(
                source,
                llm.Clue(source.kind.value, slot, round(abs(amount), 2), {}, {}),
            )
            side = clue.chosen if amount > 0 else clue.dropped
            side.setdefault(attribute, []).append(value)
    strongest = sorted(found, key=lambda source: (-found[source].strength, source.key))
    return {source: found[source] for source in strongest[:CLUES]}


def arrange(
    given: Shortlist, rng: Random
) -> tuple[list[tuple[Item, list[Source]]], llm.Answer]:
    """LLM이 정한 순서와 상품마다 고른 근거. 답에서 빠진 상품은 점수 순서로 뒤에 붙인다.

    재킷에 맞춘 상품은 LLM이 뒤로 보내도 앞에 둔다. 그 안의 순서만 LLM을 따른다.
    """
    clues = clues_of(given.tab, given.memory)
    answer = llm.arrange(
        [
            llm.Candidate(
                item.category.value,
                {name: sorted(values) for name, values in item.features.items()},
                round(item.popular, 2),
                round(like_owned(item, given.tab, given.mine_by_category), 2),
            )
            for item in given.items
        ],
        list(clues.values()),
        rng,
    )
    sources = list(clues)
    picked = {c.candidate: [sources[n] for n in c.clues] for c in answer.choices}
    rest = [place for place in range(len(given.items)) if place not in picked]
    order = [(given.items[place], picked.get(place, [])) for place in [*picked, *rest]]
    order.sort(key=lambda pair: pair[0].id not in given.fitted)
    return order, answer


def rearrange(session: Session, given: Shortlist, made_at: datetime) -> None:
    """LLM에 한 번 묻고 기록한다. 답을 쓸 수 있으면 저장해 둔 홈의 순서와 이유를 바꾼다."""
    order, answer = arrange(given, Random())
    # 그사이 탈퇴했으면 줄이 없고, 다른 배치가 다시 만들었거나 근거를 지웠으면 옛 답이다
    home = session.get(
        Home, given.user_id, with_for_update=True, populate_existing=True
    )
    if home is None:
        session.rollback()
        return
    failed = answer.error is not None
    shown = not (failed or answer.sample or home.stale) and home.computed_at == made_at
    session.add(
        HomeOrder(
            user_id=given.user_id,
            tab=given.tab,
            model=llm.NAME,
            score_order=[str(item.id) for item in given.items],
            llm_order=None if failed else [str(item.id) for item, _ in order],
            shown=shown,
            error=answer.error,
            input_tokens=answer.meter.input_tokens,
            output_tokens=answer.meter.output_tokens,
            cost_usd=answer.meter.cost_usd,
            duration_ms=answer.duration_ms,
        )
    )
    if shown:
        mine = (HomeItem.user_id == given.user_id, HomeItem.tab == given.tab)
        # 자리가 기본 키라서 먼저 모두 뒤로 비켜 둔다. 지워진 상품은 줄이 없어 건너뛴다
        session.execute(
            update(HomeItem)
            .where(*mine)
            .values(position=HomeItem.position + len(order))
            .execution_options(synchronize_session=False)
        )
        for position, (item, picked) in enumerate(order):
            jacket = given.fitted.get(item.id)
            why = reasons(item, given.memory, picked, jacket)
            session.execute(
                update(HomeItem)
                .where(*mine, HomeItem.product_id == item.id)
                .values(position=position, reasons=why)
                .execution_options(synchronize_session=False)
            )
    session.commit()


def due(session: Session) -> set[UUID]:
    """지난번 뒤로 저장, 찜, 구매가 있었거나 근거를 지우고 되돌린 사람."""
    made = {
        home.user_id: (home.computed_at - OVERLAP, home.stale)
        for home in session.scalars(select(Home))
    }
    done = union(
        select(Action.user_id, Action.created_at).where(Action.kind.in_(TRIGGERS)),
        select(OutfitSave.user_id, OutfitSave.created_at),
    ).subquery()
    return {user_id for user_id, (_, stale) in made.items() if stale} | {
        user_id
        for user_id, at in session.execute(select(done.c.user_id, done.c.created_at))
        if user_id not in made or at > made[user_id][0]
    }


def rebuild(session: Session, as_of: datetime | None = None) -> int:
    """달라질 사람의 홈만 다시 만들고 그 수를 돌려준다."""
    # 손으로 돌린 것과 주기 실행이 겹치면 줄을 선다. 읽기는 막지 않는다
    session.execute(text("LOCK TABLE homes IN EXCLUSIVE MODE"))
    # 행동의 시각과 견주니 앱이 아니라 DB의 시계로 적는다. now()는 이 트랜잭션이 시작한
    # 때라서, 배치가 도는 동안 시작한 행동은 늘 이보다 뒤다
    now = as_of or session.scalars(select(func.now())).one()
    users = due(session)
    waiting: list[Shortlist] = []
    if users:
        items = catalog(session)
        cells = {item.cell for item in items}
        sides = {
            user_id: side
            for user_id, side in session.execute(
                select(User.id, User.clothes_for).where(User.id.in_(users))
            )
        }
        # 고른 옷(남성, 여성, 고르지 않음)마다 추천해도 되는 상품
        items_for = {
            side: [item for item in items if item.cell in right]
            for side in set(sides.values())
            for right in [allowed(cells, side)]
        }
        memories = remember(session, users, now.astimezone(UTC).date())
        bought = owned(session, users)
        skip = excluded(session, users)
        bases = jackets(session, users, bought)
        by_id = {item.id: item for item in items}
        known = {
            product_id: (attributes.category, features(attributes))
            for product_id, attributes in session.execute(
                select(Product.id, Product.attributes).where(
                    Product.id.in_(set().union(*bought.values())), visible()
                )
            )
        }
        session.execute(delete(Home).where(Home.user_id.in_(users)))
        for user_id in users:
            memory = memories.get(user_id, EMPTY)
            mine = {p: known[p][1] for p in bought.get(user_id, ()) if p in known}
            personal = bool(memory.total or mine or user_id in bases)
            # 쓸 기록이 없어도 처리한 때는 남긴다. 없으면 배치마다 다시 처리한다
            session.add(Home(user_id=user_id, computed_at=now, personal=personal))
            session.flush()
            if not personal:
                continue
            my_items = items_for[sides.get(user_id)]
            by_category: defaultdict[Category, list[Features]] = defaultdict(list)
            for product_id, had in mine.items():
                by_category[known[product_id][0]].append(had)
            for tab in Tab:
                chosen = choose(my_items, tab, memory, skip[user_id], by_category)
                fitted: dict[UUID, Jacket] = {}
                if tab is Tab.CLOTHES and user_id in bases:
                    options = {
                        item.id: item.category
                        for item in my_items
                        if item.priced and item.id not in skip[user_id]
                    }
                    fitted = match(session, user_id, bases[user_id], options)
                    rest = [item for item in chosen if item.id not in fitted]
                    chosen = [*(by_id[i] for i in fitted), *rest][:KEEP]
                session.add_all(
                    HomeItem(
                        user_id=user_id,
                        tab=tab,
                        position=position,
                        product_id=item.id,
                        reasons=reasons(item, memory, jacket=fitted.get(item.id)),
                    )
                    for position, item in enumerate(chosen)
                )
                # 고를 것이 없거나 이 탭에서 한 행동이 없으면 물어볼 것이 없다
                if len(chosen) > 1 and clues_of(tab, memory):
                    waiting.append(
                        Shortlist(user_id, tab, chosen, memory, by_category, fitted)
                    )
    session.commit()
    for given in waiting:
        rearrange(session, given, now)
    return len(users)


if __name__ == "__main__":
    with Session(get_engine()) as session:
        print(f"취향 갱신: {preference.rebuild(session)}명")
        print(f"홈 갱신: {rebuild(session)}명")
