"""코디 조합(docs/tech/outfit.md). 고정한 상품은 두고 나머지 부위를 채운다.

1. 부위마다 품절, 가격, 성별과 출처(app.catalog.audience), 예산으로 거르고, 취향 점수로
   CANDIDATES개를 남긴다.
2. 고정한 상품에서 시작해 부위를 하나씩 붙이고, 단계마다 점수가 높은 BEAM벌만 남긴다.
   남은 부위에 쓸 돈까지 보고 자른다. 앞에서 비싼 것을 담으면 뒤가 나빠지기 때문이다.
3. 앞 코디에 쓴 상품을 빼고 되풀이해 RESULTS벌까지 만든다. 고정한 것만 겹친다.

한 벌의 점수 = HARMONY_WEIGHT x 어울림 + (1 - HARMONY_WEIGHT) x 취향 평균

- 어울림은 `harmony` 하나로 매긴다. 지금은 색 조화 규칙이고, 사람의 평가로 방식을
  정하면(#65) 이 함수만 바꾼다. 공개 모델의 가중치는 이용 조건을 확인하지 못해 쓰지 않는다.
- 취향은 칸별 취향 배치(app.reco.preference)의 결과를 읽기만 한다. 로그인하지 않았으면
  랭킹의 인기만 쓴다.
- 유행하는 키워드의 관련 상품(app.trend.related)이면 취향에 TREND_WEIGHT x 트렌드 점수를
  더한다. 유행이 없으면 더하는 것이 없어 취향과 인기만으로 정한다.
- 트렌드 사진(app.trend.looks)이 있으면 한 벌마다 사진 한 장을 본보기로 삼아, 사진 속 옷과
  닮은 상품의 취향에 사진 비교점수를 더한다. 유행하는 옷은 반드시 넣는다.
  사진이 모자라면 나머지는 전과 같다.
- 점수는 추천할 코디를 고르는 데만 쓰고 밖으로 내보내지 않는다.

이 파일의 `search`까지는 DB를 모른다. 실험(experiments/outfit_beam.py)이 같은 함수를 잰다.
"""

from bisect import bisect_right
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from heapq import nsmallest
from itertools import accumulate, combinations
from math import atan2, dist, exp, hypot, inf, pi, radians, sin, tau
from statistics import fmean
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.orm import Session, selectinload

from app.catalog.audience import ONE_SIDE, Cell, allowed, dressed_for, opposite
from app.catalog.marketplace import LABELS
from app.catalog.models import Product, not_sold_out, visible
from app.contract import Attributes, Category, Color, ProductKind
from app.reco import preference, ranking
from app.reco.models import Ranking, RankingRun, SlotPreference
from app.reco.preference import features
from app.trend.looks import Comparison, Guide, examples
from app.trend.related import keyword_column, rising

# 붙이는 순서. 넓은 부위부터 정한다
PARTS = (
    Category.OUTER,
    Category.DRESS,
    Category.TOP,
    Category.BOTTOM,
    Category.SHOES,
    Category.BAG,
    Category.LIP,
)
# 이유를 말할 때 쓰는 부위의 이름
PART_NAMES = dict(
    zip(
        PARTS,
        ("아우터", "원피스", "상의", "하의", "신발", "가방", "립"),
        strict=True,
    )
)
# 원피스를 입으면 상의와 하의가 없다
INSTEAD_OF_DRESS = frozenset({Category.TOP, Category.BOTTOM})

CANDIDATES = 100
# 10벌은 네 부위를 채울 때 열에 하나를 놓쳐서 넓혔다(docs/validation/outfit-beam.md)
BEAM = 20
RESULTS = 5
# 재지 않고 정한 시작값이다. 사람의 평가(#65)로 고친다
HARMONY_WEIGHT = 0.5
# 재지 않고 정한 시작값이다. 트렌드 점수가 가장 높은 100이면 취향에 이만큼 더한다.
# 취향과 인기(0~1)보다 작아서, 취향에 맞는 상품을 유행이 쉽게 뒤집지 않는다
TREND_WEIGHT = 0.2
# 재지 않고 정한 시작값이다. 사진을 따라 입으려면 취향과 인기(0~1)보다 작지 않아야 한다.
# 비슷하게 닮은 상품끼리는 취향이 가른다
LOOK_WEIGHT = 1.0
# 30장 비교에서 선택한 값. LOOK_WEIGHT는 설명·색·모양을 합친 상대 점수에만 쓴다.
IMAGE_WEIGHT = 2.0
LENGTH_WEIGHT = FIT_WEIGHT = 0.18
# 색을 모르면 상도 벌도 주지 않는다. 가상 입점사 상품에서 무작위로 고른 두 색의 평균이다
UNKNOWN = 0.9
# 채도(Lab의 C)가 이보다 낮으면 무채색처럼, 높으면 진한 색으로 본다. 베이지, 카키, 남색,
# 갈색은 20~26이라 무채색으로 다루고, 그다음으로 옅은 초록은 34다
PALE, VIVID = 26.0, 50.0
# 흔히 보색이라 하는 빨강과 초록, 파랑과 주황, 노랑과 보라는 Lab에서 124~136도 떨어져 있다
OPPOSITE = radians(135)
# 진한 색이 둘이면 색상이 같아도 이만큼 깎는다. 강조색은 하나가 무난하다
SECOND_ACCENT = 0.3


class Tone(NamedTuple):
    """색에서 어울림에 쓰는 것만 미리 계산해 둔다."""

    vivid: float  # 0(무채색)~1(진한 색)
    hue: float  # 색상환의 각도(라디안)


class Item(NamedTuple):
    """코디에 넣을 상품. 조합에 필요한 것만 있다."""

    id: UUID
    part: Category
    price: int
    tone: Tone | None  # 색을 모르면 null
    # 0~1쯤. 높을수록 이 사람에게 맞는다. 유행하는 상품이면 TREND_WEIGHT까지 더 높다
    taste: float
    # 가격 정보가 있는지. 없으면 price는 0이고 값이 아니다. 예산이 있으면 후보에서 빼고
    # (recommend), 고정한 상품에 없으면 예산을 받지 않는다(narrow)
    priced: bool = True
    # 누구에게 추천할지 정할 때 보는 것. DB에서 읽은 상품에만 있다
    cell: Cell | None = None


Weights = tuple[float, float]
Shares = Mapping[tuple[str, str], Mapping[str, float]]


class Look(NamedTuple):
    items: tuple[Item, ...]
    price: int  # 가격을 아는 상품의 합
    score: float


@dataclass
class CannotCompose(Exception):
    """맞는 코디가 없다. 대화(#66)가 무엇을 풀지 물을 수 있게 이유를 나눠 담는다."""

    message: str
    part: Category | None = None  # 넣을 상품이 없는 부위
    minimum: int | None = None  # 예산을 이만큼으로 늘리면 된다


# ---------- 어울림 ----------
def tone_of(color: Color | None) -> Tone | None:
    if color is None:
        return None
    vivid = (hypot(color.a, color.b) - PALE) / (VIVID - PALE)
    return Tone(min(1.0, max(0.0, vivid)), atan2(color.b, color.a))


def pair_harmony(one: Tone | None, other: Tone | None) -> float:
    """두 색이 어울리는 정도(0~1).

    한쪽이라도 무채색에 가까우면 1이다. 둘 다 진하면 조금 낮고, 그중에서는 색상환에서
    가깝거나(유사색) 마주 볼 때(보색) 높고, 그 사이가 가장 낮다.
    """
    if one is None or other is None:
        return UNKNOWN
    if not (both := one.vivid * other.vivid):
        return 1.0
    apart = abs(one.hue - other.hue)
    turn = min(min(apart, tau - apart) / OPPOSITE, 1.0)  # 0은 같은 색, 1은 보색
    clash = SECOND_ACCENT + (1 - SECOND_ACCENT) * sin(turn * pi) ** 2
    return 1 - both * clash


def harmony(items: Sequence[Item]) -> float:
    """한 벌의 어울림(0~1). 바꿔 끼울 곳이다(#65). 하나뿐이면 따질 것이 없어 1이다."""
    tones = [item.tone for item in items]
    pairs = [pair_harmony(one, other) for one, other in combinations(tones, 2)]
    return sum(pairs) / len(pairs) if pairs else 1.0


def score(items: Sequence[Item], hopes: Sequence[float] = ()) -> float:
    """hopes는 아직 안 채운 부위에서 기대할 수 있는 취향 점수다. 다 채웠으면 없다."""
    tastes = sum(item.taste for item in items) + sum(hopes)
    taste = tastes / (len(items) + len(hopes))
    total = HARMONY_WEIGHT * harmony(items)
    # 더한 순서 때문에 생긴 끝자리 차이로 동점을 가르지 않는다
    return round(total + (1 - HARMONY_WEIGHT) * taste, 9)


# ---------- 조합 탐색 ----------
def by_score(look: Look) -> tuple[float, int, tuple[UUID, ...]]:
    """높은 점수, 낮은 총액, 상품 ID 순. 같은 입력이면 늘 같은 순서다."""
    return -look.score, look.price, tuple(item.id for item in look.items)


def narrow(
    options: Mapping[Category, Iterable[Item]],
    pinned: Sequence[Item],
    budget: int | None,
    limit: int = CANDIDATES,
) -> dict[Category, list[Item]]:
    """부위마다 예산 안에서 넣을 수 있는 상품을 취향이 높은 순서로 limit개 남긴다."""
    # 가격을 모르는 것이 있으면 총액이 예산 안인지 말할 수 없다
    unknown = next((item for item in pinned if not item.priced), None)
    if budget is not None and unknown:
        raise CannotCompose(
            f"고정한 상품({PART_NAMES[unknown.part]})은 가격 정보가 없어서 예산에"
            " 맞출 수 없어요. 예산을 풀면 코디를 볼 수 있어요",
            part=unknown.part,
        )
    found = {part: list(items) for part, items in options.items()}
    for part, items in found.items():
        if not items:
            raise CannotCompose("지금 살 수 있는 상품이 없어요", part=part)
    cheapest = {
        part: min(item.price for item in items) for part, items in found.items()
    }
    least = sum(item.price for item in pinned) + sum(cheapest.values())
    if budget is not None and least > budget:
        raise CannotCompose(
            f"이 예산으로는 한 벌을 채울 수 없어요. {least:,}원부터 돼요",
            minimum=least,
        )

    narrowed = {}
    for part, items in found.items():
        # 다른 부위를 가장 싸게 채웠을 때 여기에 쓸 수 있는 돈
        room = None if budget is None else budget - least + cheapest[part]
        fits = sorted(
            (item for item in items if room is None or item.price <= room),
            key=lambda item: (-item.taste, not item.priced, item.price, item.id),
        )
        kept = fits[:limit]
        # 가장 싼 것을 남겨 둬야 예산이 빠듯해도 반드시 한 벌이 나온다
        if all(item.price > cheapest[part] for item in kept):
            kept[-1] = next(item for item in fits if item.price == cheapest[part])
        narrowed[part] = kept
    return narrowed


def best_taste(items: Iterable[Item]) -> Callable[[float], float]:
    """돈을 주면 그 안에서 살 수 있는 가장 높은 취향 점수를 알려 주는 함수."""
    by_price = sorted(items, key=lambda item: item.price)
    prices = [item.price for item in by_price]
    best = list(accumulate((item.taste for item in by_price), max))
    return lambda money: best[bisect_right(prices, money) - 1]


def search(
    pinned: Sequence[Item],
    candidates: Mapping[Category, Sequence[Item]],
    budget: int | None = None,
    beam: int = BEAM,
    comparisons: Mapping[UUID, Comparison] | None = None,
) -> Look:
    """Beam Search로 찾은 가장 높은 점수의 코디. candidates는 narrow를 거친 것이다."""
    parts = [part for part in PARTS if part in candidates]
    cheapest = [min(item.price for item in candidates[part]) for part in parts]
    hope = [best_taste(candidates[part]) for part in parts]
    looks = [Look(tuple(pinned), sum(item.price for item in pinned), 0.0)]
    for step, part in enumerate(parts):
        later = range(step + 1, len(parts))
        room = inf if budget is None else budget - sum(cheapest[step + 1 :])
        grown = []
        for look in looks:
            for item in candidates[part]:
                price = look.price + item.price
                spare = room - price
                if spare < 0:  # 남은 부위를 가장 싸게 채워도 예산을 넘는다
                    continue
                items = (*look.items, item)
                hopes = [hope[i](cheapest[i] + spare) for i in later]
                grown.append(Look(items, price, score(items, hopes)))
        looks = nsmallest(beam, grown, key=by_score)
    if not comparisons:
        return looks[0]
    # 완성된 상위 코디끼리만 원본의 색 배치와 모양을 비교한다.
    return min(
        (look._replace(score=photo_score(look, comparisons)) for look in looks),
        key=by_score,
    )


def photo_score(look: Look, comparisons: Mapping[UUID, Comparison]) -> float:
    """옷 사이의 색 차이가 원본과 얼마나 다른지 비교한다. 안 보인 부위는 뺀다."""
    visible = [comparisons[it.id] for it in look.items if it.id in comparisons]
    changes = [match.delta for match in visible if match.delta is not None]
    shapes = [match.visual for match in visible if match.visual is not None]
    total = look.score
    if shapes:
        total += 0.25 * fmean(shapes)
    if changes:
        total += 0.15 * exp(-fmean(hypot(*d) for d in changes) / 45)
    if len(changes) > 1:
        error = fmean(dist(a, b) for a, b in combinations(changes, 2))
        total += 0.25 * exp(-error / 45)
    return total


def photo_bonus(near: float, match: Comparison | None) -> float:
    bonus = LOOK_WEIGHT * near
    if match is None:
        return bonus
    if match.visual is not None:
        bonus += IMAGE_WEIGHT * match.visual
    if match.delta is not None:
        bonus -= 0.22 * (1 - exp(-hypot(*match.delta) / 35))
    return bonus - LENGTH_WEIGHT * match.length_differs - FIT_WEIGHT * match.fit_differs


def follow(
    guide: Guide, options: Mapping[Category, Sequence[Item]]
) -> dict[Category, list[Item]] | None:
    """사진 속 옷과 닮은 상품의 취향을 올린다. 확인한 부위에는 걸러 둔 후보만 쓴다.

    점수만 올리면 취향이나 색에 밀려 유행하는 옷이 빠진 코디가 나온다. 넣을 수 있는
    그 옷이 없으면 따라 입을 수 없으므로 None이다.
    """
    comparisons = guide.comparisons or {}
    # 사진에서 확인한 부위는 분석할 때 거른 후보 안에서만 고른다.
    # 옛 사진에는 비교값이 없으므로 유행하는 부위만 제한한다.
    restricted = {guide.part, *(Category(match.part) for match in comparisons.values())}
    wanted = {
        part: [
            item._replace(
                taste=item.taste
                + photo_bonus(guide.close[item.id], comparisons.get(item.id))
            )
            if item.id in guide.close
            else item
            for item in items
            if part not in restricted or item.id in guide.close
        ]
        for part, items in options.items()
    }
    return None if any(wanted.get(part) == [] for part in restricted) else wanted


def compose(
    pinned: Sequence[Item],
    options: Mapping[Category, Sequence[Item]],
    budget: int | None = None,
    seen: Collection[UUID] = (),
    guides: Iterable[Guide] = (),
) -> list[Look]:
    """서로 다른 코디를 좋은 것부터 RESULTS벌까지 만든다.

    guides는 본보기로 삼을 사진이다. 앞에서부터 한 벌에 하나씩 쓰고, 예산이나 재고 때문에
    따라 입을 수 없는 사진은 건너뛴다. 다 쓰면 나머지는 사진 없이 만든다.

    앞 코디에 쓴 상품과 이미 본 상품을 빼고 찾는다. 이미 본 것을 빼서 한 벌도 안 되면
    그것까지 다시 넣는다. 채울 부위가 없으면 고정한 것만으로 한 벌이다.
    """

    def left() -> dict[Category, list[Item]]:
        return {
            part: [item for item in items if item.id not in used]
            for part, items in options.items()
        }

    looks: list[Look] = []
    used = set(seen)
    size = RESULTS if options else 1
    for guide in guides:
        if len(looks) == size:
            break
        if wanted := follow(guide, left()):
            try:
                look = search(
                    pinned,
                    narrow(wanted, pinned, budget),
                    budget,
                    comparisons=guide.comparisons,
                )
            except CannotCompose:
                continue
            looks.append(look)
            used.update(item.id for item in look.items)
    while len(looks) < size:
        try:
            look = search(pinned, narrow(left(), pinned, budget), budget)
        except CannotCompose:
            if looks:
                break
            look = search(pinned, narrow(options, pinned, budget), budget)
            used.clear()
        looks.append(look)
        used.update(item.id for item in look.items)
    return sorted(looks, key=by_score)


def wearable(
    guides: Iterable[Guide], options: Mapping[Category, Sequence[Item]]
) -> list[Guide]:
    """유행하는 옷을 넣을 수 있는 사진만 남긴다. options는 비운 부위를 빼기 전의 것이다.

    성별과 출처로 거르면 그 옷이 모두 빠질 수 있다. 부위가 통째로 비면 `follow`는 그 옷을
    고정한 것으로 보고 사진을 따르므로, 여기서 먼저 뺀다.
    """
    have = {part: {item.id for item in items} for part, items in options.items()}
    return [
        guide
        for guide in guides
        if guide.part not in have or have[guide.part] & guide.close.keys()
    ]


def one_sided(
    pinned: Sequence[Item],
    options: Mapping[Category, Sequence[Item]],
    budget: int | None = None,
    seen: Collection[UUID] = (),
    guides: Sequence[Guide] = (),
    fill: bool = True,
) -> list[Look]:
    """누구 옷인지 모를 때. 한 벌 안에서는 남성용과 여성용을 섞지 않는다.

    양쪽으로 만들어 좋은 것부터 고른다. fill이 아니면 한쪽에 없는 부위는 비워 둔다.
    """
    looks: list[Look] = []
    failed: list[CannotCompose] = []
    for side in sorted(ONE_SIDE):
        mine = {
            part: [i for i in items if not i.cell or not opposite(i.cell.gender, side)]
            for part, items in options.items()
        }
        photos = wearable(guides, mine)
        if not fill:
            mine = {part: items for part, items in mine.items() if items}
        try:
            looks += compose(pinned, mine, budget, seen, photos)
        except CannotCompose as error:
            failed.append(error)
    if not looks:
        raise min(failed, key=lambda error: error.minimum or inf)
    chosen: list[Look] = []
    used: set[UUID] = set()
    for look in sorted(looks, key=by_score):
        new = {item.id for item in look.items[len(pinned) :]}
        if not new & used and len(chosen) < RESULTS:
            chosen.append(look)
            used |= new
    return chosen


# ---------- DB ----------
_popularity: dict[str, tuple[datetime | None, Shares]] = {}


def popularity(session: Session) -> Shares:
    """속성 값의 인기. 상품을 모두 읽어야 해서, 랭킹 배치가 다시 돌 때만 새로 센다."""
    at = session.scalar(select(RankingRun.computed_at))
    if "last" not in _popularity or _popularity["last"][0] != at:
        _popularity["last"] = at, preference.popularity(session)
    return _popularity["last"][1]


def taste_reader(
    session: Session, user_id: UUID | None
) -> Callable[[Attributes, float], float]:
    """상품의 속성과 인기(0~1)를 주면 이 사람의 취향 점수를 돌려주는 함수를 만든다.

    칸별 취향의 점수에서 인기 자리에 있는 속성 값의 몫을 상품 자체의 인기로 바꾼다.
    그래야 인기순보다 나았다(docs/validation/virtual-users.md). 기록이 없으면 인기다.
    """
    mine = (
        session.scalars(
            select(SlotPreference).where(SlotPreference.user_id == user_id)
        ).all()
        if user_id
        else []
    )
    if not mine:
        return lambda attributes, popular: popular

    shares = popularity(session)
    # 값마다 (더할 것, 인기에 곱할 것). 기록이 없는 값은 인기 그대로다
    parts = {
        (row.slot, row.attribute, row.value): (
            row.score
            - (1 - row.confidence)
            * shares.get((row.slot, row.attribute), {}).get(row.value, 0.0),
            1 - row.confidence,
        )
        for row in mine
    }

    @cache
    def of_attribute(part: str, name: str, values: frozenset[str]) -> Weights:
        found = [parts.get((part, name, value), (0.0, 1.0)) for value in sorted(values)]
        return fmean(add for add, _ in found), fmean(times for _, times in found)

    def taste(attributes: Attributes, popular: float) -> float:
        found = [
            of_attribute(attributes.category.value, name, values)
            for name, values in features(attributes).items()
        ]
        if not found:
            return popular
        return sum(add + times * popular for add, times in found) / len(found)

    return taste


def offered() -> ColumnElement[bool]:
    """코디에 새로 넣을 수 있는 상품. 가격을 알고 품절이 아니거나, 원본 쇼핑몰에서 판다.

    쇼핑몰에서 온 상품은 재고를 모르고 가격도 없을 수 있다. 사는 곳이 원본 페이지라 넣는다.
    """
    return or_(
        and_(Product.price.is_not(None), not_sold_out()),
        Product.source.in_(tuple(LABELS)),
    )


def load_items(
    session: Session, user_id: UUID | None, parts: Collection[Category]
) -> list[tuple[Item, bool]]:
    """그 부위의 상품과, 코디에 새로 넣을 수 있는지(offered)."""
    category = Product.attributes["category"].astext
    trends = rising(session)
    rows = session.execute(
        select(
            Product.id,
            Product.price,
            Product.attributes,
            Ranking.score,
            offered(),
            keyword_column(trends),
            Product.gender,
            Product.kind,
        )
        .outerjoin(Ranking, Ranking.product_id == Product.id)
        .where(
            visible(),
            category.in_([part.value for part in parts]),
        )
    ).all()
    popular = ranking.popularity(
        (product_id, attributes.category, points)
        for product_id, _, attributes, points, *_ in rows
        if points is not None
    )
    taste = taste_reader(session, user_id)

    def bonus(keyword: str | None) -> float:
        return TREND_WEIGHT * trends[keyword].score / 100 if keyword else 0.0

    return [
        (
            Item(
                product_id,
                attributes.category,
                price or 0,
                tone_of(attributes.color),
                taste(attributes, popular.get(product_id, 0.0)) + bonus(keyword),
                priced=price is not None,
                cell=Cell(attributes.category, gender, kind, price is not None),
            ),
            bool(usable),
        )
        for product_id, price, attributes, _, usable, keyword, gender, kind in rows
    ]


def recommend(
    session: Session,
    user_id: UUID | None = None,
    pinned: Sequence[UUID] = (),
    budget: int | None = None,
    parts: Collection[Category] | None = None,
    seen: Collection[UUID] = (),
    only: Collection[UUID] | None = None,
    told: bool = False,
) -> list[list[Product]]:
    """고정한 상품에 어울리는 코디를 좋은 것부터 돌려준다. 홈과 대화(#66)도 이것을 부른다.

    parts를 주지 않으면 파는 상품이 있는 부위를 모두 채운다. 고정한 상품은 품절이어도
    그대로 둔다. 이미 가진 옷일 수 있다. 예산은 고정한 상품까지 더한 총액이다.
    가격 정보가 없는 상품도 고정할 수 있지만, 예산을 함께 주면 맞출 수 없다
    (docs/tech/data-sources.md의 "가격 없는 상품"). 예산이 있으면 후보에서도 뺀다.
    seen은 이미 본 상품이다. 되도록 빼지만, 빼면 한 벌이 안 될 때는 다시 넣는다.
    only를 주면 그 상품만 후보로 쓴다. "치마로"처럼 말한 조건에 맞는 것이다(edit.py).
    told면 only가 사람이 말한 조건이다. 성별과 출처까지 맞는 것이 없으면 말한 대로 준다.
    맞출 수 없으면 CannotCompose를 낸다.
    """
    items = load_items(session, user_id, PARTS)
    known = {item.id: item for item, _ in items}
    fixed = [known[product_id] for product_id in pinned if product_id in known]
    if len(fixed) < len(pinned):
        raise CannotCompose("코디에 넣을 수 없는 상품이에요")
    taken = [item.part for item in fixed]
    wanted = set(PARTS if parts is None else parts) - set(taken)
    if Category.DRESS in taken:
        wanted -= INSTEAD_OF_DRESS
    elif parts is None or taken and INSTEAD_OF_DRESS & set(taken):
        wanted.discard(Category.DRESS)
    if len(set(taken)) < len(taken) or (
        Category.DRESS in {*taken, *wanted} and INSTEAD_OF_DRESS & {*taken, *wanted}
    ):
        raise CannotCompose("함께 입을 수 없는 상품이에요. 하나만 고정해 주세요")

    found = [
        item
        for item, usable in items
        if usable and item.part in wanted and (only is None or item.id in only)
    ]
    # 예산에 맞출 수 없는 것부터 뺀다. 성별과 출처는 남은 것 안에서 따진다
    unpriced = budget is not None and any(not item.priced for item in found)
    if unpriced:
        found = [item for item in found if item.priced]
    worn = [item.cell for item in fixed if item.cell]
    cells = {item.cell for item in found if item.cell}
    right = allowed(
        cells,
        dressed_for(session, user_id, [cell.gender for cell in worn]),
        samples=bool(worn)
        and all(cell.kind is ProductKind.VIRTUAL_SELLER for cell in worn),
    )
    if told:
        filled = {cell.category for cell in right}
        right |= {cell for cell in cells if cell.category not in filled}
    options: dict[Category, list[Item]] = {part: [] for part in wanted}
    for item in found:
        if item.cell in right:
            options[item.part].append(item)
    guides = wearable(examples(session, pinned), options)
    if parts is None:
        options = {part: items for part, items in options.items() if items}
    if not fixed and not options and unpriced:
        raise CannotCompose(
            "가격 정보가 있는 상품이 없어서 예산에 맞출 수 없어요."
            " 예산을 풀면 코디를 볼 수 있어요"
        )
    if not fixed and not options:
        raise CannotCompose("지금 살 수 있는 상품이 없어요")

    sides = {
        item.cell.gender for items in options.values() for item in items if item.cell
    }
    if ONE_SIDE <= sides and not ONE_SIDE & {cell.gender for cell in worn}:
        looks = one_sided(fixed, options, budget, seen, guides, parts is not None)
    else:
        looks = compose(fixed, options, budget, seen, guides)
    products = {
        product.id: product
        for product in session.scalars(
            select(Product)
            .where(Product.id.in_({item.id for look in looks for item in look.items}))
            .options(selectinload(Product.sizes))
        )
    }
    order = {part: i for i, part in enumerate(PARTS)}
    return [
        sorted(
            (products[item.id] for item in look.items),
            key=lambda product: order[product.attributes.category],
        )
        for look in looks
    ]
