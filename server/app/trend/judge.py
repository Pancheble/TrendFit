"""트렌드 유형 판정. 검색량만 보고 꾸준히 유행, 반짝 유행, 시즌을 가른다.

기준과 이유는 docs/algorithms/validation/trend-backtest.md에 먼저 적어 두었다. 바꾸면 그 문서도
함께 고친다. 그 주까지의 값만 쓰고, 전체에 같은 수를 곱해도 결과가 같다.

- 예년 값: 작년 같은 때와, 지난 3년 같은 때의 중앙값 가운데 높은 쪽. 작년 겨울이
  유난히 따뜻했거나 줄었다가 회복한 것을 유행으로 보지 않는다.
- 예년의 몇 배인지를 두 가지로 잰다. 이어진 것은 4주 합으로, 튄 것은 한 주로 잰다.
  튄 것은 예년 앞뒤 4주의 최고와 견줘, 계절이나 명절이 몇 주 당겨진 것을 걸러 낸다.
"""

from collections.abc import Callable, Sequence
from datetime import date
from statistics import fmean, median
from typing import NamedTuple

from app.trend.models import TrendType

# 백테스트 전에 정한 기준이다(docs/algorithms/validation/trend-backtest.md)
YEAR = 52
PAST_YEARS = 3  # 한 해가 이상해도 나머지가 바로잡는 가장 작은 수
MONTH = 4  # 설과 추석이 해마다 움직이는 폭이기도 하다
HOLD = 12  # 이만큼 이어지면 유지된 것이다. 한 분기
# 예년의 몇 배부터 높다고 보나. 정점에서 이만큼 넘게 빠지면 유지된 것이 아니다
HIGH = 1.5
# 튀었다고, 계절이 있다고 보는 배수. 정점에서 이만큼 넘게 빠지면 반짝 유행도 끝났다
JUMP = 2.0
FLOOR = 0.01  # 거의 찾지 않던 때는 최댓값의 1%로 친다. 0으로 나누지 않는다

# 출처의 신뢰도(0.3)는 출처가 검색량 하나뿐이라 아직 잴 수 없다. 나머지로 나눈다
WEIGHTS = {"growth": 0.4, "recency": 0.2, "persistence": 0.1}


class Judgement(NamedTuple):
    type: TrendType
    score: int
    reason: str
    year_on_year: int | None


def judge(weeks: Sequence[date], values: Sequence[float]) -> Judgement | None:
    """마지막 주의 판정. 자료가 부족하면 None이다."""
    last = len(values) - 1
    top = max(values, default=0)
    if top <= 0 or last < 2 * YEAR + HOLD + MONTH:
        return None
    v = [max(value / top, FLOOR) for value in values]

    def month(i: int) -> float:
        return sum(v[i - MONTH + 1 : i + 1])

    def around(i: int) -> float:
        return max(v[max(0, i - MONTH) : i + MONTH + 1])

    def middle(i: int, pick: Callable[[int], float]) -> float:
        past = (i - YEAR * k for k in range(1, PAST_YEARS + 1))
        return median(pick(j) for j in past if j >= MONTH)

    def usual(i: int, pick: Callable[[int], float]) -> float:
        return max(pick(i - YEAR), middle(i, pick))

    def held(i: int) -> float:
        return month(i) / usual(i, month)

    def burst(i: int) -> float:
        return v[i] / usual(i, around)

    def run(times: Callable[[int], float]) -> int:
        """몇 주째 예년보다 높은지."""
        count = 0
        while last - count >= 2 * YEAR and times(last - count) >= HIGH:
            count += 1
        return count

    quarter = range(last - HOLD + 1, last + 1)
    helds, bursts = [held(i) for i in quarter], [burst(i) for i in quarter]
    # 4주 합은 늦게 높아진다. 뛰기 전을 그만큼 더 거슬러 봐야 반짝 유행이 끝나고
    # 꾸준히 유행이 되는 사이에 유행이 아니라고 하는 때가 줄어든다
    calm = min(burst(i) for i in range(last - HOLD - MONTH + 1, last + 1))
    long, short = run(held), run(burst)
    before = month(last - YEAR)
    growth = month(last) / before - 1
    # 작년에 거의 찾지 않던 말은 몇 %라고 해도 뜻이 없다
    year_on_year = None if before <= MONTH * FLOOR * 2 else round(growth * 100)

    # 평소에도 한 주 사이에 1.5배씩 오르내리면 1.5배 오른 것이 신호가 아니다
    swing = median(
        max(v[i], v[i - 1]) / min(v[i], v[i - 1])
        for i in range(last - YEAR + 1, last + 1)
    )

    if swing >= HIGH:
        kind, count, line = TrendType.NONE, 0, helds
        reason = "찾는 사람이 적어 아직 알 수 없어요"
    elif long >= HOLD and helds[-1] >= max(helds) / HIGH:
        kind, count, line = TrendType.STEADY, long, helds
        reason = f"{long}주째 높은 수준을 유지하고 있어요"
    elif (
        (short >= 3 or (short == 2 and bursts[-1] > bursts[-2]))
        and max(bursts) >= JUMP * calm
        and bursts[-1] >= max(bursts) / JUMP
    ):
        kind, count, line = TrendType.FLASH, short, bursts
        since = (
            HOLD - 1 - bursts.index(max(bursts))
        )  # 정점에 처음 닿은 것이 몇 주 전인지
        if bursts[-1] < max(bursts):
            rose = max(short - since, 1)
            reason = f"{rose}주 만에 올랐고 내려가기 시작했어요"
        elif bursts[-1] == bursts[-2]:
            reason = f"{short}주째 높은 수준이고 지난주와 비슷해요"
        else:
            reason = f"{short}주째 빠르게 오르고 있어요"
    else:
        count, line = long, helds
        months = busy_months(weeks, v)
        if months:
            kind = TrendType.SEASON
            reason = f"매년 {months}에 많이 찾아요"
        elif max(helds[-1], bursts[-1]) >= HIGH:
            kind = TrendType.NONE
            reason = "작년 이맘때보다 많이 찾지만 아직 유행은 아니에요"
        else:
            kind, reason = TrendType.NONE, "작년 이맘때와 비슷하게 찾아요"

    parts = {
        "growth": min(max(growth, 0), 1),
        "recency": line[-1] / max(line),
        "persistence": min(count / HOLD, 1),
    }
    score = sum(WEIGHTS[name] * part for name, part in parts.items())
    return Judgement(
        kind, round(score / sum(WEIGHTS.values()) * 100), reason, year_on_year
    )


def busy_months(weeks: Sequence[date], v: Sequence[float]) -> str | None:
    """해마다 많이 찾는 달. 지난 3년의 중앙값이 가운데보다 두 배 넘게 높은 때다."""
    last = len(v) - 1
    if last < PAST_YEARS * YEAR + MONTH:
        return None
    usual = {}
    for i in range(last - YEAR + 1, last + 1):
        past = (i - YEAR * k for k in range(1, PAST_YEARS + 1))
        usual[i] = median(fmean(v[j - MONTH + 1 : j + 1]) for j in past if j >= MONTH)
    line = JUMP * median(usual.values())
    busy = {weeks[i].month for i, value in usual.items() if value >= line}
    if not busy or len(busy) == 12:
        return None
    # 이어진 달을 묶는다. 12월과 1월도 이어진다
    spans = []
    for first in sorted(m for m in busy if (m - 2) % 12 + 1 not in busy):
        end = first
        while end % 12 + 1 in busy:
            end = end % 12 + 1
        spans.append(f"{first}월" if first == end else f"{first}~{end}월")
    return ", ".join(spans)


def without_season(weeks: Sequence[date], values: Sequence[float]) -> list[float]:
    """계절을 뺀 값. 지난 3년 같은 때가 그해 평균의 몇 배였는지로 나눈다.

    견줄 지난해가 없으면 그대로 둔다. 거의 찾지 않던 때를 얼마로 칠지는 받은 값의
    최댓값으로 정하니, 뒤의 값이 섞이면 안 될 때는 잘라서 준다.
    """
    floor = max(values, default=0) * FLOOR or 1
    v = [max(value, floor) for value in values]
    half = YEAR // 2
    found = []
    for i, value in enumerate(values):
        shapes = [
            fmean(v[j - MONTH // 2 : j + MONTH // 2 + 1])
            / fmean(v[j - half : j + half])
            for j in (i - YEAR * k for k in range(1, PAST_YEARS + 1))
            if j >= half
        ]
        found.append(value / median(shapes) if shapes else value)
    return found
