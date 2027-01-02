"""개인 스타일 프로필의 형식과 계산(#185). DB를 모르는 순수 함수다.

서비스의 DB에서는 personal.py가 형식을 바꿔 부른다. 지금은 대화로 찾기만 쓴다(#187).

상품 특성(Item) + 행동 기록(Event) + 점수 규칙(Rules) → 프로필(Profile) → LLM 요약(Summary)

여기서는 특성의 이름을 모른다. 상품 스키마가 바뀌면 바꿔 주는 표(style_traits.py)만 고친다.

    값의 점수 = (고른 근거 - 버린 근거 + 빌린 취향) / (그 값의 근거 + prior)
    확신도   = 그 값의 근거 / (그 값의 근거 + prior)
    근거     = 행동의 세기 x 시간 감쇠 x 특성의 신뢰도

- 분모에 그 값의 근거만 넣는다. 홈(home.py)은 그 특성의 근거를 모두 넣어서, 여러 색을
  고루 좋아하면 좋아하는 색마다 점수가 낮아진다.
- 상품 점수는 아는 특성의 몫을 더하기만 하고 아는 특성의 수로 나누지 않는다. 그래서
  모르는 특성은 0(좋지도 싫지도 않음)이다. 좋아하는 값보다는 뒤, 싫어하는 값보다는 앞이다.
- 상품 점수는 같은 그룹 안에서만 견준다. 그룹마다 있는 특성의 수가 다르다.
- 흔한 값(면 소재 등)은 누구나 많이 골라서 점수가 오른다. 거의 모든 상품에 있으니
  순서는 거의 바뀌지 않지만, 요약에 적으면 취향처럼 읽힌다. 그래서 요약에는 상품에
  흔한 정도보다 많이 고른 값만 넣는다(lift).
- 인기는 넣지 않는다. 기록이 없으면 모두 0이니 부르는 쪽이 인기순 등으로 정한다.
"""

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from datetime import UTC, date, datetime
from math import fsum
from typing import Any, NamedTuple

from app.reco.models import ActionKind
from app.reco.preference import OFF, ON, decay

Traits = Mapping[str, Mapping[str, float]]  # 특성 → 값 → 신뢰도(0~1)
Common = Mapping[tuple[str, str, str], float]  # (그룹, 특성, 값) → 흔한 정도(0~1)
ALL = "*"  # 그룹을 나누지 않은 전체 취향
NOT_TASTE = (ActionKind.ONLY_THIS_TIME, ActionKind.AWKWARD_REVERT)
MAX_VALUE_LENGTH = 30  # 판매자가 쓴 긴 글이 값으로 들어와 LLM에 가지 않게 한다


class Item(NamedTuple):
    """상품 특성. 모르는 특성은 traits에 없다."""

    id: str
    group: str
    traits: Traits


class Event(NamedTuple):
    """행동 기록. 있었던 일만 적는다. 좋아한 것인지는 Rules로 나중에 매긴다."""

    user: str
    product: str
    kind: ActionKind
    at: datetime
    where: str | None = None  # 누른 화면. 점수에는 쓰지 않는다
    # 취소가 가리키는 것: 장바구니의 사이즈, 주문의 줄, 칸 바꾸기의 번호
    ref: str | None = None
    instead_of: str | None = None  # 칸 바꾸기에서 뺀 상품
    sold_out: bool = False  # 뺀 상품이 그때 품절이었다. 싫어서 뺀 것인지 알 수 없다


class Rules(NamedTuple):
    """점수 규칙. 숫자만 바꿔 실험한다."""

    strength: Mapping[ActionKind, float]
    caps: Mapping[ActionKind, float]  # 한 값에 쌓일 수 있는 세기의 합
    importance: Mapping[str, float]  # 특성 → 중요도. 없는 특성은 1이다
    half_life_days: float
    prior: float  # 0보다 크다. 근거가 이만큼이면 확신도가 반이다
    borrow: float  # 기록이 없는 그룹이 전체 취향을 빌리는 세기. 1을 넘기지 않는다
    sure: float  # 확신도가 이만큼이면 확실한 취향이다
    guess: float  # 이만큼이면 짐작이다. 더 낮으면 LLM에 알리지 않는다
    lift: float  # 흔한 정도보다 이만큼 많이 골라야 좋아한다고 요약한다
    sure_lines: int
    guess_lines: int


class Stated(NamedTuple):
    """직접 말한 것. 배운 취향과 섞지 않는다."""

    trait: str
    value: str
    like: bool
    group: str | None = None  # None이면 모든 그룹
    session: str | None = None  # "이번만"이면 그 대화의 ID, 계속이면 None


class Taste(NamedTuple):
    """행동으로 배운 취향 하나."""

    score: float  # -1(피한다)~1(고른다)
    confidence: float  # 이 그룹에 쌓인 근거의 양. 맞을 확률이 아니다
    sources: Mapping[str, float]  # 근거 → 더하거나 뺀 세기. 빌린 것은 없다
    # 고른 것 중 이 값의 몫 / 같은 그룹 상품 중 이 값의 몫. 1이면 흔해서 고른 만큼이다.
    # 점수에는 쓰지 않고 요약할 때만 본다
    lift: float


class Profile(NamedTuple):
    user: str
    learned: Mapping[tuple[str, str, str], Taste]  # (그룹 또는 ALL, 특성, 값)
    stated: tuple[Stated, ...]


class Line(NamedTuple):
    group: str | None  # None이면 모든 그룹
    trait: str
    value: str
    like: bool
    sure: bool


class Summary(NamedTuple):
    """LLM이 배경으로 읽는 것. 누구의 것인지와 근거가 된 상품은 없다."""

    tastes: tuple[Line, ...]
    always: tuple[Stated, ...]
    now: tuple[Stated, ...]  # 지금 찾는 것


class _Signal(NamedTuple):
    source: str
    kind: ActionKind
    weight: float
    group: str
    chosen: Traits
    dropped: Traits


class _Tally(NamedTuple):
    net: float
    gross: float
    sources: Mapping[str, float]

    @property
    def chosen(self) -> float:
        return (self.gross + self.net) / 2


def source_of(event: Event) -> str:
    """근거를 지울 때 쓰는 이름. 지금 앱(preference.py)과 같다."""
    if event.kind in (ActionKind.SWAP, *NOT_TASTE):
        return f"swap:{event.ref}"
    return f"product:{event.product}"


def _differing(one: Traits, other: Traits) -> Traits:
    """둘 다 아는 특성에서 one에만 있는 값."""
    return {
        trait: {v: c for v, c in values.items() if v not in other[trait]}
        for trait, values in one.items()
        if trait in other
    }


def _signals(
    events: Iterable[Event], items: Mapping[str, Item], rules: Rules, today: date
) -> list[_Signal]:
    """취소한 것과 "이번만"을 뺀다. 상품 하나에서는 가장 센 행동 하나만 센다."""
    events = sorted(events, key=lambda event: event.at)
    not_taste = {event.ref for event in events if event.kind in NOT_TASTE}
    standing: dict[tuple[str, ActionKind, str | None], Event] = {}
    found: list[_Signal] = []
    for event in events:
        if event.kind in ON:
            standing[event.product, ON[event.kind], event.ref] = event
        elif event.kind in OFF:
            standing.pop((event.product, OFF[event.kind], event.ref), None)
        elif event.kind == ActionKind.SWAP and event.ref not in not_taste:
            new = items.get(event.product)
            old = items.get(event.instead_of) if event.instead_of else None
            if new is None or (event.instead_of and old is None):
                continue
            found.append(
                _Signal(
                    source_of(event),
                    event.kind,
                    rules.strength[event.kind]
                    * decay(event.at, today, rules.half_life_days),
                    new.group,
                    _differing(new.traits, old.traits) if old else new.traits,
                    _differing(old.traits, new.traits)
                    if old and not event.sold_out
                    else {},
                )
            )
    strongest: dict[str, _Signal] = {}
    for (product, kind, _), event in standing.items():
        if (item := items.get(product)) is None:
            continue
        weight = rules.strength[kind] * decay(event.at, today, rules.half_life_days)
        if product not in strongest or weight > strongest[product].weight:
            strongest[product] = _Signal(
                source_of(event), kind, weight, item.group, item.traits, {}
            )
    return [*found, *strongest.values()]


def _tally(signals: Collection[_Signal], rules: Rules) -> dict[tuple[str, str], _Tally]:
    """(특성, 값)마다 근거를 더한다. 행동마다의 상한은 신뢰도를 곱하기 전에 건다."""
    parts: defaultdict[tuple[str, str], list[tuple[_Signal, float]]]
    parts = defaultdict(list)
    for signal in signals:
        for sign, traits in ((1, signal.chosen), (-1, signal.dropped)):
            for trait, values in traits.items():
                for value, trust in values.items():
                    parts[trait, value].append((signal, sign * trust))
    tallies = {}
    for key, found in parts.items():
        by_kind: defaultdict[ActionKind, list[float]] = defaultdict(list)
        for signal, _ in found:
            by_kind[signal.kind].append(signal.weight)
        scale = {
            kind: min(1.0, rules.caps[kind] / total)
            for kind, weights in by_kind.items()
            if kind in rules.caps and (total := fsum(weights)) > 0
        }
        amounts = [(s, s.weight * scale.get(s.kind, 1.0) * t) for s, t in found]
        sources: defaultdict[str, float] = defaultdict(float)
        for signal, amount in amounts:
            sources[signal.source] += amount
        tallies[key] = _Tally(
            # fsum은 더하는 순서가 달라도 값이 같다
            fsum(amount for _, amount in amounts),
            fsum(abs(amount) for _, amount in amounts),
            dict(sources),
        )
    return tallies


def common(items: Iterable[Item]) -> Common:
    """(그룹, 특성, 값)이 그 그룹의 그 특성에서 차지하는 몫."""
    total: defaultdict[tuple[str, str], float] = defaultdict(float)
    by_value: defaultdict[tuple[str, str, str], float] = defaultdict(float)
    for item in items:
        for trait, values in item.traits.items():
            for value, trust in values.items():
                total[item.group, trait] += trust
                by_value[item.group, trait, value] += trust
    return {key: amount / total[key[:2]] for key, amount in by_value.items()}


def _chosen(tally: Mapping[tuple[str, str], _Tally]) -> dict[str, float]:
    """특성마다 고른 근거의 합."""
    amount: defaultdict[str, float] = defaultdict(float)
    for (trait, _), found in tally.items():
        amount[trait] += found.chosen
    return dict(amount)


def build(
    user: str,
    events: Iterable[Event],
    items: Mapping[str, Item],
    rules: Rules,
    now: datetime,
    *,
    stated: Iterable[Stated] = (),
    session: str | None = None,
    forgotten: Mapping[str, datetime] | None = None,
    usual: Common | None = None,
) -> Profile:
    """한 사람의 프로필을 원본에서 처음부터 만든다.

    items에는 행동한 상품만이 아니라 상품 전체를 준다. 흔한 값을 알아야 한다. 흔한 정도를
    따로 셌으면(common) usual로 주고 items에는 행동한 상품만 넣어도 된다.
    forgotten은 근거 → 지운 때다. 그때까지의 행동을 처음부터 없던 것으로 본다.
    session은 지금 대화다. 다른 대화에서 "이번만"으로 말한 것은 버린다.
    """
    gone = forgotten or {}
    signals = _signals(
        (
            event
            for event in events
            if event.user == user
            and not (
                (until := gone.get(source_of(event))) is not None and event.at <= until
            )
        ),
        items,
        rules,
        now.astimezone(UTC).date(),
    )
    often = common(items.values()) if usual is None else usual
    whole = _tally(signals, rules)
    by_group = {
        group: _tally([s for s in signals if s.group == group], rules)
        for group in {signal.group for signal in signals}
    }
    picked = {group: _chosen(own) for group, own in by_group.items()}

    def lift(groups: Collection[str], key: tuple[str, str], found: _Tally) -> float:
        """그룹마다 고른 만큼 흔한 정도를 섞어서 견준다."""
        trait = key[0]
        expected = fsum(
            picked[group].get(trait, 0.0) * often.get((group, *key), 0.0)
            for group in groups
        )
        total = fsum(picked[group].get(trait, 0.0) for group in groups)
        mine = _chosen(whole)[trait] if len(groups) > 1 else total
        return found.chosen / mine / (expected / total) if expected and mine else 0.0

    learned = {
        (ALL, *key): Taste(
            found.net / (found.gross + rules.prior),
            found.gross / (found.gross + rules.prior),
            found.sources,
            lift(by_group.keys(), key, found),
        )
        for key, found in whole.items()
    }
    nothing = _Tally(0.0, 0.0, {})
    for group, own in by_group.items():
        # 자기 기록을 두 번 세지 않게 다른 그룹의 것만 빌린다
        others = _tally([s for s in signals if s.group != group], rules)
        amount: defaultdict[str, float] = defaultdict(float)
        for (trait, _), found in own.items():
            amount[trait] += found.gross
        for key in own.keys() | {key for key in others if key[0] in amount}:
            mine, lent = own.get(key, nothing), others.get(key, nothing)
            # 이 그룹의 기록이 쌓일수록 덜 빌린다
            share = rules.borrow * rules.prior / (rules.prior + amount[key[0]])
            learned[(group, *key)] = Taste(
                (mine.net + share * lent.net / (lent.gross + rules.prior))
                / (mine.gross + rules.prior),
                mine.gross / (mine.gross + rules.prior),
                mine.sources,
                lift([group], key, mine),
            )
    return Profile(
        user,
        learned,
        tuple(s for s in stated if s.session is None or s.session == session),
    )


def taste(profile: Profile, rules: Rules, group: str, trait: str, value: str) -> float:
    """-1~1. 이번에 말한 것, 늘 그렇다고 말한 것, 배운 것 순서로 본다. 모르면 0이다."""
    said = [
        s
        for s in profile.stated
        if (s.trait, s.value) == (trait, value) and s.group in (None, group)
    ]
    if said:
        last = ([s for s in said if s.session is not None] or said)[-1]
        return 1.0 if last.like else -1.0
    if found := profile.learned.get((group, trait, value)):
        return found.score
    if found := profile.learned.get((ALL, trait, value)):
        # 이 그룹에는 기록이 없어서 빌리기만 한다
        return rules.borrow * found.score / rules.prior
    return 0.0


def score(item: Item, profile: Profile, rules: Rules) -> float:
    """같은 그룹의 상품끼리 견주는 점수."""
    return fsum(
        rules.importance.get(trait, 1.0)
        * fsum(
            trust * taste(profile, rules, item.group, trait, value)
            for value, trust in values.items()
        )
        # 값이 여럿이어도 특성 하나의 몫을 넘지 않는다
        / max(1.0, fsum(values.values()))
        for trait, values in item.traits.items()
    )


def _clash(line: Line, said: Stated) -> bool:
    return (line.trait, line.value) == (said.trait, said.value) and (
        line.group is None or said.group in (None, line.group)
    )


def summarize(profile: Profile, rules: Rules) -> Summary:
    """확신도와 점수가 모두 큰 취향 몇 개. 중요한 특성부터 적는다.

    직접 말한 값과 겹치는 취향은 뺀다.
    """
    by_value: defaultdict[tuple[str, str], list[tuple[str, Taste]]] = defaultdict(list)
    for (group, trait, value), found in profile.learned.items():
        if group != ALL and found.confidence > 0 and len(value) <= MAX_VALUE_LENGTH:
            by_value[trait, value].append((group, found))
    lines: list[tuple[float, Line]] = []
    for (trait, value), rows in by_value.items():
        whole = profile.learned[ALL, trait, value]
        # 여러 그룹에서 방향이 같으면 한 줄로, 아니면 그룹마다 적는다
        same = len(rows) > 1 and len({found.score > 0 for _, found in rows}) == 1
        shown: list[tuple[str | None, Taste]] = [(None, whole)] if same else [*rows]
        for where, found in shown:
            # 고른 적도 버린 적도 많아 반반이면 확신도가 높아도 취향이 아니다
            level = min(found.confidence, abs(found.score))
            common = found.score > 0 and found.lift < rules.lift
            if level >= rules.guess and not common:
                line = Line(where, trait, value, found.score > 0, level >= rules.sure)
                if not any(_clash(line, said) for said in profile.stated):
                    lines.append((level * rules.importance.get(trait, 1.0), line))
    lines.sort(key=lambda pair: (-pair[0], pair[1].trait, pair[1].value, str(pair[1])))
    return Summary(
        (
            *[line for _, line in lines if line.sure][: rules.sure_lines],
            *[line for _, line in lines if not line.sure][: rules.guess_lines],
        ),
        tuple(s for s in profile.stated if s.session is None),
        tuple(s for s in profile.stated if s.session is not None),
    )


def for_llm(summary: Summary) -> dict[str, Any]:
    """LLM에 보낼 모양. 취향은 이 요청에서만 쓰는 번호로 부른다."""

    def said(one: Stated) -> dict[str, Any]:
        return {
            "group": one.group or "all",
            "trait": one.trait,
            "value": one.value,
            "likes": one.like,
        }

    return {
        "learned": [
            {
                "number": number,
                "group": line.group or "all",
                "trait": line.trait,
                "value": line.value,
                "likes": line.like,
                "certainty": "sure" if line.sure else "guess",
            }
            for number, line in enumerate(summary.tastes, 1)
        ],
        "always_said": [said(one) for one in summary.always],
        "looking_for_now": [said(one) for one in summary.now],
    }
