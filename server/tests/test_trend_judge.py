"""트렌드 판정기. 여기 나오는 검색량은 모두 만든 값이고, 판정기의 성능을 재는 것이 아니다."""

import json
import math
import random
import subprocess
import sys
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.trend.datalab import Series
from app.trend.judge import judge, without_season
from app.trend.models import TrendType
from experiments.trend_backtest import Case, report, walk

STEADY, FLASH, SEASON, NONE = (
    TrendType.STEADY,
    TrendType.FLASH,
    TrendType.SEASON,
    TrendType.NONE,
)
WEEKS = [date(2016, 1, 4) + timedelta(weeks=i) for i in range(560)]
RISE = 500  # 오르기 시작한 주
Shape = Callable[[int, random.Random], float]


def make(shape: Shape, seed: int = 0) -> list[float]:
    rng = random.Random(seed)
    return [shape(i, rng) * math.exp(rng.gauss(0, 0.06)) for i in range(len(WEEKS))]


def winter(i: int, early: int = 0, height: float = 5) -> float:
    """해마다 12월 하순이 가장 높다. early주만큼 당길 수 있다."""
    far = abs((WEEKS[i].timetuple().tm_yday + 7 * early) % 365 - 355)
    return 1 + height * math.exp(-((min(far, 365 - far) / 35) ** 2))


def steady(i: int, _: random.Random) -> float:
    return 2.4 if i >= RISE else 1


def slow(i: int, _: random.Random) -> float:
    """석 달에 걸쳐 2.4배가 되어 유지된다."""
    return 1 + 1.4 / (1 + math.exp((RISE + 8 - i) / 4))


def flash(i: int, _: random.Random) -> float:
    """5주 만에 6배가 되고 4주마다 반으로 준다."""
    if i < RISE:
        return 1
    return 1 + 5 * min((i - RISE + 1) / 5, 0.5 ** ((i - RISE - 4) / 4))


def types(shape: Shape, start: int = 400, seed: int = 0) -> list[TrendType | None]:
    """start부터 한 주씩 걸어가며 그 주까지만 보고 판정한다."""
    values = make(shape, seed)
    found = [judge(WEEKS[: i + 1], values[: i + 1]) for i in range(start, len(WEEKS))]
    return [f and f.type for f in found]


def test_올라서_유지되면_꾸준히_유행이고_1년이_지나면_평소가_된다() -> None:
    found = types(steady)
    before, after = found[: RISE - 400], found[RISE - 400 :]

    assert set(before) == {NONE}
    assert after[20] == after[40] == STEADY
    # 작년에도 이만큼 찾았으면 더는 새 유행이 아니다
    long_after = make(lambda i, _: 2.4 if i >= RISE - 80 else 1)
    last = judge(WEEKS, long_after)
    assert last and last.type == NONE


def test_반짝_유행에서_꾸준히_유행으로_끊기지_않고_넘어간다() -> None:
    year = types(steady)[RISE - 400 :][:48]  # 1년이 지나면 평소가 된다
    first = year.index(FLASH)

    assert set(year[first:]) == {FLASH, STEADY}
    assert year[-1] == STEADY


def test_짧게_튀면_오를_때_잡고_꺼지면_반짝_유행이_아니다() -> None:
    found = types(flash)
    first = found.index(FLASH)

    assert first + 400 <= RISE + 3  # 정점은 RISE + 4다
    assert STEADY not in found
    assert found[-1] == NONE
    values = make(flash)
    rising, falling = (
        judge(WEEKS[: i + 1], values[: i + 1]) for i in (RISE + 3, RISE + 6)
    )
    assert rising and "빠르게 오르고" in rising.reason
    assert falling and "내려가기 시작" in falling.reason
    # 아직 예년의 두 배여도 정점의 반 아래로 내려가면 끝난 것이다
    over = judge(WEEKS[: RISE + 13], values[: RISE + 13])
    assert values[RISE + 12] > 1.8 and over and over.type == NONE


@pytest.mark.parametrize(
    ("ending", "kind", "said"),
    [
        ([20, 21], FLASH, "2주째 빠르게 오르고 있어요"),
        # 2주째면 더 오르고 있어야 반짝 유행이다(문서의 "판정 기준")
        ([20, 20], NONE, "작년 이맘때보다 많이 찾지만 아직 유행은 아니에요"),
        ([20, 19], NONE, "작년 이맘때보다 많이 찾지만 아직 유행은 아니에요"),
        ([10, 10], NONE, "작년 이맘때와 비슷하게 찾아요"),
        ([20, 20, 20], FLASH, "3주째 높은 수준이고 지난주와 비슷해요"),
        ([19, 20, 20], FLASH, "3주째 높은 수준이고 지난주와 비슷해요"),
        ([20, 19, 20], FLASH, "3주째 빠르게 오르고 있어요"),
        ([20, 20, 21], FLASH, "3주째 빠르게 오르고 있어요"),
        ([20, 20, 19], FLASH, "1주 만에 올랐고 내려가기 시작했어요"),
        ([18, 20, 19], FLASH, "2주 만에 올랐고 내려가기 시작했어요"),
    ],
)
def test_오르는지_그대로인지_내려가는지를_나눠_말한다(
    ending: list[float], kind: TrendType, said: str
) -> None:
    values = [10.0] * 248 + ending

    found = judge(WEEKS[: len(values)], values)

    assert found and (found.type, found.reason) == (kind, said)


def test_매년_오는_계절은_시즌이고_많이_찾는_달을_말한다() -> None:
    assert set(types(lambda i, _: winter(i))) == {SEASON}
    last = judge(WEEKS, make(lambda i, _: winter(i)))
    assert last and last.reason == "매년 11~2월에 많이 찾아요"


def test_계절이_있어도_예년보다_크게_늘면_유행이다() -> None:
    found = types(lambda i, _: winter(i) * (2.4 if i >= RISE else 1))

    assert STEADY in found[RISE - 400 :]
    assert not {STEADY, FLASH} & set(found[: RISE - 400])


@pytest.mark.parametrize("seed", range(3))
@pytest.mark.parametrize(
    "shape",
    [
        lambda i, _: 1,
        lambda i, _: winter(i),
        lambda i, _: winter(i, early=3 if i > 450 else 0),
        lambda i, _: winter(i, height=2 if 440 < i < 480 else 5),
        lambda i, _: 3 if i % 52 == 5 + (i // 52) % 4 else 1,
        lambda i, _: 1.1 ** (i / 52),
        lambda i, _: 0.5 if 440 < i < 500 else 1,
        lambda i, _: 6 if i == RISE else 1,
        lambda i, rng: rng.choice([0, 0, 1, 2, 5]),
    ],
    ids=[
        "늘 비슷함",
        "겨울마다",
        "겨울이 3주 일찍 옴",
        "작년 겨울만 덜 찾음",
        "움직이는 명절",
        "해마다 10%씩 늘어남",
        "줄었다가 회복함",
        "한 주만 튐",
        "거의 찾지 않음",
    ],
)
def test_유행이_아닌_것을_유행이라고_하지_않는다(shape: Shape, seed: int) -> None:
    assert not {STEADY, FLASH} & set(types(shape, seed=seed))


def test_찾는_사람이_적으면_알_수_없다고_말한다() -> None:
    few = judge(WEEKS, make(lambda i, rng: rng.choice([0, 0, 1, 2, 5])))
    assert few and few.type == NONE
    assert few.reason == "찾는 사람이 적어 아직 알 수 없어요"


def test_전체에_같은_수를_곱해도_판정이_같다() -> None:
    # 데이터랩은 받은 기간의 최댓값을 100으로 맞춰 준다. 기간이 바뀌면 전체가 함께 바뀐다
    values = make(steady)
    assert judge(WEEKS, values) == judge(WEEKS, [v * 0.37 for v in values])


def test_자료가_짧거나_모두_0이면_판정하지_않는다() -> None:
    assert judge(WEEKS[:100], make(steady)[:100]) is None
    assert judge(WEEKS, [0.0] * len(WEEKS)) is None
    assert judge([], []) is None


def test_작년에_거의_없던_말은_몇_퍼센트라고_하지_않는다() -> None:
    new = judge(
        WEEKS[: RISE + 4], make(lambda i, _: 50 if i >= RISE else 0)[: RISE + 4]
    )
    assert new and new.type == FLASH
    assert new.year_on_year is None


def test_계절을_빼면_해마다_오는_높낮이가_사라진다() -> None:
    values = make(lambda i, _: winter(i))[-104:]
    flat = without_season(WEEKS, make(lambda i, _: winter(i)))[-104:]

    assert max(values) / min(values) > 5
    assert max(flat) / min(flat) < 1.6


def case(truth: str) -> Case:
    return Case.model_validate(
        {
            "name": truth,
            "words": [truth],
            "truth": truth,
            "start": WEEKS[RISE - 40],
            "end": WEEKS[RISE + 40],
        }
    )


def test_백테스트는_그_주_뒤의_값을_보지_않는다() -> None:
    values = make(flash)

    result = walk(case("flash"), Series(WEEKS, values))

    # 뒤를 모두 지우고 그 주에 판정한 것과 같다
    for week, found in zip(result.weeks, result.types, strict=True):
        until = WEEKS.index(week) + 1
        alone = judge(WEEKS[:until], values[:until])
        assert alone and alone.type == found


def test_기간이_끝난_뒤의_값이_정점과_결과를_바꾸지_않는다() -> None:
    first, last = 202, 216
    values = [0.1] * (last + 1)
    for middle in (46, 98, 150):
        values[middle - 2 : middle + 3] = [1.0] * 5
    values[first] = 0.7
    values[209:213] = [0.2, 0.25, 0.3, 0.4]
    flashed = Case.model_validate(
        {
            "name": "말",
            "words": ["말"],
            "truth": "flash",
            "start": WEEKS[first],
            "end": WEEKS[last],
        }
    )

    ended = walk(flashed, Series(WEEKS[: last + 1], values))
    later = walk(flashed, Series(WEEKS[: last + 2], [*values, 100.0]))
    # 뒤에 큰 값이 오면 데이터랩은 앞의 값을 같은 비율로 줄여 준다
    scaled = walk(flashed, Series(WEEKS[: last + 1], [v / 100 for v in values]))

    assert ended.right
    for other in (later, scaled):
        assert (other.weeks, other.types, other.caught, other.peak, other.right) == (
            ended.weeks,
            ended.types,
            ended.caught,
            ended.peak,
            ended.right,
        )


def test_백테스트는_늦은_것과_대조군이_울린_것을_틀렸다고_적는다() -> None:
    flashed, stayed, calm, alarmed = (
        walk(case(truth), Series(WEEKS, make(shape)))
        for truth, shape in (
            ("flash", flash),
            ("steady", slow),
            ("season", lambda i, _: winter(i)),
            ("none", flash),
        )
    )

    assert flashed.right and flashed.in_time
    # 천천히 오르면 12주를 기다리는 동안 정점이 지난다(문서의 "미리 아는 한계")
    assert stayed.case.is_trend and not stayed.right
    assert calm.right and calm.alarms == 0
    assert not alarmed.right and alarmed.alarms == 1
    text = report([flashed, stayed, calm, alarmed], made_up=True)
    assert "정점 전에 잡은 비율: 1/2 (50%)" in text
    assert "오경보: 1회" in text
    assert "틀린 말: steady, none" in text
    assert "성능이 아니다" in text


def test_백테스트_명령은_만든_값이라고_밝힌다(tmp_path: Path) -> None:
    done = subprocess.run(
        [
            *(sys.executable, "-m", "experiments.trend_backtest"),
            *("--made-up", "--out", str(tmp_path)),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("※ 만든 값")
    assert json.loads((tmp_path / "results.json").read_text("utf-8"))["만든 값"]
    assert "실제 검색량이 아니다" in (tmp_path / "01.svg").read_text("utf-8")
