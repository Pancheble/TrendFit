"""트렌드 판정 백테스트(#53): `python -m experiments.trend_backtest`

과거의 한 주 한 주로 돌아가, 그 주까지의 검색량만 보고 판정했으면 맞았을지 본다.
기준과 재는 방법은 docs/algorithms/validation/trend-backtest.md에 먼저 적어 두었다.

- 어떤 말로 잴지는 trend_cases.json에 적는다. 목록은 팀이 정한다.
- 데이터랩 키가 있어야 한다. 키 없이 코드가 도는지만 볼 때는 --made-up을 붙인다.
  만든 값으로 나온 숫자는 판정기의 성능이 아니다.
- 결과에는 검색량이 없다. 그래프는 계절을 뺀 값이지만, 네이버의 답을 받기 전에는
  공개하지 않게 .gitignore에 넣은 폴더에 쓴다.
"""

import argparse
import json
import math
import random
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path
from statistics import fmean
from typing import Annotated, Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.trend import datalab
from app.trend.datalab import Series
from app.trend.judge import judge, without_season
from app.trend.keywords import Word
from app.trend.models import TrendType
from experiments.charts import BOLD, END, GRID, INK, SOFT, WIDTH, label, svg

CASES = Path(__file__).with_name("trend_cases.json")
OUT = Path(__file__).with_name("trend_backtest_out")
TRENDS = (TrendType.STEADY, TrendType.FLASH)
NAMES = {
    TrendType.STEADY: "꾸준히 유행",
    TrendType.FLASH: "반짝 유행",
    TrendType.SEASON: "시즌",
    TrendType.NONE: "유행 아님",
}


class Case(BaseModel):
    """재는 말 하나. 실제로 떴던 말이거나, 뜨지 않은 대조군이다."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Word
    words: Annotated[tuple[Word, ...], Field(min_length=1, max_length=5)]
    # 정답. none은 늘 비슷하게 찾는 꾸준한 대조군이다
    truth: Literal["steady", "flash", "season", "none"]
    # 이 기간의 모든 주를 판정한다. 유행이면 뜨기 전부터 정점이 지날 때까지
    start: date
    end: date

    @model_validator(mode="after")
    def in_order(self) -> "Case":
        if self.start >= self.end:
            raise ValueError("start가 end보다 앞이어야 한다")
        return self

    @property
    def is_trend(self) -> bool:
        return self.truth in ("steady", "flash")


class CaseFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str
    cases: list[Case]


class Result(NamedTuple):
    case: Case
    weeks: list[date]  # 판정한 주
    types: list[TrendType | None]
    values: list[float]  # 계절을 뺀 값. 저장하지 않고 그래프에만 쓴다
    peak: date
    caught: date | None  # 처음으로 유행이라고 한 주
    alarms: int  # 유행이라고 한 구간의 수

    @property
    def in_time(self) -> bool:
        return self.caught is not None and self.caught < self.peak

    @property
    def right(self) -> bool:
        """유행은 정점 전에 잡고 유형까지 맞아야, 대조군은 한 번도 울리지 않아야 맞다."""
        if not self.case.is_trend:
            return self.alarms == 0
        return self.in_time and self.case.truth in self.types


def top(case: Case, values: Sequence[float]) -> int:
    """정점. 반짝 유행은 계절을 뺀 값이 가장 높은 주다.

    꾸준히 유행은 높은 채로 이어져 가장 높은 주가 한참 뒤에 온다. 그러면 늦게 잡아도
    "정점 전"이 되므로, 4주 평균이 최고의 90%에 처음 닿은 주로 엄하게 잡는다.
    """
    if case.truth != "steady":
        return values.index(max(values))
    level = [fmean(values[max(0, i - 3) : i + 1]) for i in range(len(values))]
    return next(i for i, value in enumerate(level) if value >= 0.9 * max(level))


def walk(case: Case, series: Series) -> Result:
    # 기간이 끝난 뒤의 값은 판정에도, 정답인 정점에도 들어가지 않게 버린다
    ended = sum(week <= case.end for week in series.weeks)
    series = Series(series.weeks[:ended], series.values[:ended])
    weeks: list[date] = []
    types: list[TrendType | None] = []
    for i, week in enumerate(series.weeks):
        if case.start <= week:
            # 그 주까지만 잘라 준다. 뒤의 값은 판정에 들어갈 수 없다
            found = judge(series.weeks[: i + 1], series.values[: i + 1])
            weeks.append(week)
            types.append(found.type if found else None)
    if not weeks:
        raise SystemExit(f"{case.name}: {case.start}~{case.end}에 검색량이 없다")
    # 정점은 다 지난 뒤에 정하는 정답이라 끝난 주까지 본다
    whole = dict(
        zip(series.weeks, without_season(series.weeks, series.values), strict=True)
    )
    values = [whole[week] for week in weeks]
    on = [found in TRENDS for found in types]
    return Result(
        case,
        weeks,
        types,
        values,
        peak=weeks[top(case, values)],
        caught=next((week for week, up in zip(weeks, on, strict=True) if up), None),
        alarms=sum(
            up and not before for up, before in zip(on, [False, *on], strict=False)
        ),
    )


def report(results: Sequence[Result], made_up: bool) -> str:
    lines = []
    if made_up:
        lines.append(
            "※ 만든 값으로 코드가 도는지만 본 것이다. 판정기의 성능이 아니다.\n"
        )
    lines += [
        "| 말 | 정답 | 처음 잡은 주 | 정점 | 유행이라고 한 구간 | 결과 |",
        "| --- | --- | --- | --- | ---: | --- |",
    ]
    for r in results:
        early = (r.peak - r.caught).days // 7 if r.caught else None
        side = "전" if early is None or early > 0 else "뒤"
        when = (
            "못 잡음" if early is None else f"{r.caught} (정점 {abs(early)}주 {side})"
        )
        lines.append(
            f"| {r.case.name} | {NAMES[TrendType(r.case.truth)]} "
            f"| {when if r.case.is_trend else r.caught or '-'} "
            f"| {r.peak if r.case.is_trend else '-'} | {r.alarms} "
            f"| {'맞음' if r.right else '**틀림**'} |"
        )
    trends = [r for r in results if r.case.is_trend]
    controls = [r for r in results if not r.case.is_trend]
    caught = sum(r.in_time for r in trends)
    share = f"{caught / len(trends):.0%}" if trends else "-"
    alarms = sum(r.alarms for r in controls)
    lines += [
        "",
        f"- 정점 전에 잡은 비율: {caught}/{len(trends)} ({share}). 목표 70% 이상",
        f"- 대조군 {len(controls)}개의 오경보: {alarms}회. 목표 0회",
        f"- 틀린 말: {', '.join(r.case.name for r in results if not r.right) or '없음'}",
    ]
    return "\n".join(lines)


def draw(result: Result, made_up: bool) -> str:
    """계절을 뺀 값, 유행이라고 한 주(띠), 정점(점선)."""
    left, top, wide, tall = 56, 84, WIDTH - 96, 220
    step = wide / max(len(result.weeks) - 1, 1)
    high = max(result.values) or 1
    colors = {TrendType.STEADY: "#257de0", TrendType.FLASH: "#f47230"}

    def px(i: int) -> float:
        return left + i * step

    body = [
        label(24, 58, f"정답: {NAMES[TrendType(result.case.truth)]}", 13, INK),
        label(
            WIDTH - 24,
            58,
            "선: 계절을 뺀 검색량 · 띠: 파랑 꾸준히 유행, 주황 반짝 유행",
            12,
            SOFT,
            END,
        ),
    ]
    for i, found in enumerate(result.types):
        if found in colors:
            body.append(
                f'<rect x="{px(i) - step / 2:.1f}" y="{top}" width="{step:.1f}" '
                f'height="{tall}" fill="{colors[found]}" opacity="0.18"/>'
            )
    body.append(
        f'<line x1="{left}" y1="{top + tall}" x2="{left + wide}" y2="{top + tall}" '
        f'stroke="{GRID}"/>'
    )
    line = " ".join(
        f"{px(i):.1f},{top + tall - value / high * tall:.1f}"
        for i, value in enumerate(result.values)
    )
    body.append(
        f'<polyline points="{line}" fill="none" stroke="{INK}" stroke-width="2"/>'
    )
    if result.case.is_trend:
        x = px(result.weeks.index(result.peak))
        body.append(
            f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{top + tall}" '
            f'stroke="{SOFT}" stroke-dasharray="4 4"/>'
        )
        body.append(label(x, top - 6, "정점", 12, SOFT, ' text-anchor="middle"'))
    for i in (0, len(result.weeks) - 1):
        anchor = END if i else ""
        body.append(
            label(px(i), top + tall + 20, str(result.weeks[i]), 11, SOFT, anchor)
        )
    note = " (만든 값)" if made_up else ""
    if made_up:
        body.append(
            label(
                left + 8, top + 18, "만든 값이다. 실제 검색량이 아니다", 13, SOFT, BOLD
            )
        )
    return svg(f"{result.case.name}{note}", top + tall + 40, body)


def made_up(case: Case) -> Series:
    """코드가 도는지 볼 때 쓰는 만든 값. 실제 검색량이 아니다."""
    rng = random.Random(case.name)
    weeks = [date(2016, 1, 4) + timedelta(weeks=i) for i in range(560)]
    middle = (case.start - weeks[0]).days // 7 + 20
    values = []
    for i, week in enumerate(weeks):
        level = 20.0
        if case.truth == "season":
            # 12월 하순이 가장 높다. 해가 바뀌어도 끊기지 않게 가까운 쪽으로 잰다
            far = abs(week.timetuple().tm_yday - 355)
            level *= 1 + 5 * math.exp(-((min(far, 365 - far) / 35) ** 2))
        elif case.truth == "steady":
            level *= 1 + 1.4 / (1 + math.exp((middle + 12 - i) / 4))
        elif case.truth == "flash" and i >= middle:
            level *= 1 + 5 * min((i - middle + 1) / 5, 0.5 ** ((i - middle - 4) / 4))
        values.append(level * math.exp(rng.gauss(0, 0.06)))
    top = max(values)
    return Series(weeks, [round(value / top * 100, 5) for value in values])


def load(path: Path = CASES) -> list[Case]:
    return CaseFile.model_validate_json(path.read_text("utf-8")).cases


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--cases", type=Path, default=CASES)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument(
        "--made-up", action="store_true", help="만든 값으로 코드가 도는지만 본다"
    )
    args = parser.parse_args()

    results = []
    for case in load(args.cases):
        if args.made_up:
            series = made_up(case)
        else:
            try:
                series = datalab.weekly(case.words, datalab.today() - datalab.DAY)
            except datalab.Unavailable as error:
                raise SystemExit(
                    f"{case.name}: 검색량을 받지 못했다. {error}"
                ) from None
        results.append(walk(case, series))

    args.out.mkdir(parents=True, exist_ok=True)
    for i, result in enumerate(results, start=1):
        path = args.out / f"{i:02d}.svg"
        path.write_text(draw(result, args.made_up), encoding="utf-8")
    saved = {
        "만든 값": args.made_up,
        "결과": [
            {
                "말": r.case.name,
                "정답": r.case.truth,
                "처음 잡은 주": r.caught and r.caught.isoformat(),
                "정점": r.peak.isoformat(),
                "유행이라고 한 구간": r.alarms,
                "맞음": r.right,
                "주마다의 판정": [found and found.value for found in r.types],
            }
            for r in results
        ],
    }
    (args.out / "results.json").write_text(
        json.dumps(saved, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    print(report(results, args.made_up))


if __name__ == "__main__":
    main()
