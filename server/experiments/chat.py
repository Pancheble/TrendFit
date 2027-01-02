"""대화로 조건을 더하고, 바꾸고, 지우는 말을 얼마나 맞게 읽는지 센다(#66, #137).

    uv run python -m experiments.chat
    AWS_PROFILE=... AGENT_MODEL=global.amazon.nova-2-lite-v1:0 uv run python -m experiments.chat

뒤에 파일 이름(chat_scenarios.json)을 주면 그것만 잰다. AGENT_MODEL이 없으면 예시 해석기를, 있으면 그 LLM을 잰다. LLM이면 말 하나의 시간, 토큰,
비용도 적는다. 코디를 부르는 말(#104)과 화장품·상세를 부르는 말(#137)은 상품을 찾는 말과
따로 센다. 시나리오와 정답은 chat_*.json에 있고, 해석기를 만들기 전에 정했다. DB와 검색
엔진은 쓰지 않고 해석기(app/agent/listen.py의 `understand`)만 부른다.

- 한 말 뒤의 조건 전체가 정답과 같아야 맞은 것이다. 하나라도 더 있거나 빠지면 틀린 것이다.
- 다음 말은 정답의 조건에서 이어 간다. 앞에서 틀린 것이 뒤의 점수까지 깎지 않게 한다.
- 조건으로 쓰지 못한 말이 있는 차례(`told`)는, 못 썼다고 알렸는지도 따로 센다.
"""

import json
import statistics
import sys
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from threading import Lock
from typing import Any, NamedTuple

from botocore.exceptions import ClientError

from app import llm
from app.agent import listen
from app.agent.change import OutfitChange, Thing, Tool
from app.agent.listen import Heard, understand
from app.cosmetics.conditions import Conditions
from app.cosmetics.conditions import apply as apply_cosmetics
from app.outfit.listen import KINDS as SORTS
from app.search.reader import SearchConditions

FILES = {
    "만들면서 본 시나리오": "chat_scenarios.json",
    "보지 않고 만든 시나리오": "chat_unseen.json",
}
KINDS = {"add": "추가", "change": "수정", "remove": "삭제", "none": "그대로 둘 말"}
OUTFIT_FILES = {
    "코디, 만들면서 본 시나리오": "chat_outfit_scenarios.json",
    "코디, 보지 않고 만든 시나리오": "chat_outfit_unseen.json",
}
OUTFIT_KINDS = {
    "call": "부르기와 고정",
    "budget": "예산",
    "release": "고정 풀기",
    "product": "상품 찾기",
    "none": "그대로 둘 말",
}
TOOL_FILES = {"화장품과 상세": "chat_tools.json"}
TOOL_KINDS = {
    "cosmetics": "화장품",
    "detail": "상세",
    "product": "상품 찾기",
    "none": "그대로 둘 말",
}
# 취향을 가리키는 말(#189). 정답 모양은 화장품과 상세(check_tools)와 같다
TASTE_FILES = {
    "취향 말, 만들면서 본 것": "chat_taste.json",
    "취향 말, 보지 않고 만든 것": "chat_taste_unseen.json",
}
TASTE_KINDS = {
    "with": "취향과 조건",
    "ignore": "취향 무시와 조건",
    "only": "취향만",
    "none": "그대로 둘 말",
}
# LLM에 한꺼번에 보내는 말. listen.py의 자리(8개)보다 적어야 줄을 서지 않는다
AT_ONCE = 4
GAP = 1.5  # 초. 계정의 분당 요청 한도가 낮아 띄워 보낸다
WAIT = 15  # 초. 거절당하면 기다린다. 다른 일이 한도를 쓰고 있으면 오래 걸린다
TRIES = 240
# 100만 토큰의 값(달러, 입력과 출력). AWS 가격 목록의 서울 리전, 2026-12-29
PRICES = {
    "global.amazon.nova-2-lite-v1:0": (0.36, 2.96),
    "apac.amazon.nova-lite-v1:0": (0.071, 0.284),
    "global.anthropic.claude-haiku-4-5-20251001-v1:0": (1.0, 5.0),
}


class Call(NamedTuple):
    seconds: float
    input_tokens: int
    output_tokens: int


CALLS: list[Call] = []
ERRORS: Counter[str] = Counter()


class Checked(NamedTuple):
    scenarios: int
    total: Counter[str]
    right: Counter[str]
    told: int  # 못 썼다고 알려야 하는 말
    silent: list[str]  # 그중 알리지 않은 것
    wrong: list[tuple[str, dict[str, Any], dict[str, Any]]]  # 말, 정답, 읽은 것
    whole: int  # 처음부터 끝까지 맞은 시나리오


def filled(conditions: SearchConditions) -> dict[str, Any]:
    """비어 있지 않은 조건. 값의 순서는 뜻이 없다."""
    return {
        name: sorted(value) if isinstance(value, list) else value
        for name, value in conditions.model_dump(mode="json").items()
        if value not in ([], None, "")
    }


def each(work: list[Callable[[], Heard]]) -> list[Heard]:
    """LLM이면 나눠 보내고 순서대로 받는다. 말마다 앞의 조건이 정해져 있어 서로 기다리지 않는다."""
    if not listen.model():
        return [one() for one in work]
    with ThreadPoolExecutor(AT_ONCE) as pool:
        return list(pool.map(lambda one: one(), work))


def failed(heard: Heard) -> dict[str, Any]:
    """잘못 읽은 것과 읽지 못한 것(형식이 틀렸거나 늦음)을 가른다."""
    return {"읽지 못함": True} if heard.failed else {}


def check(file: str) -> Checked:
    scenarios = json.loads(Path(__file__).with_name(file).read_text())
    total: Counter[str] = Counter()
    right: Counter[str] = Counter()
    told = whole = 0
    silent = []
    wrong: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    asks: list[Callable[[], Heard]] = []
    for scenario in scenarios:
        before = SearchConditions()
        for turn in scenario["turns"]:
            asks.append(partial(understand, turn["said"], before))
            before = SearchConditions.model_validate(turn["after"])
    answers = iter(each(asks))
    for scenario in scenarios:
        missed = len(wrong)
        for turn in scenario["turns"]:
            heard = next(answers)
            before = SearchConditions.model_validate(turn["after"])
            expected, found = filled(before), filled(heard.conditions)
            total[turn["kind"]] += 1
            if found == expected:
                right[turn["kind"]] += 1
            else:
                wrong.append((turn["said"], expected, found | failed(heard)))
            if turn.get("told"):
                told += 1
                if not (heard.unused or heard.failed):
                    silent.append(turn["said"])
        whole += len(wrong) == missed
    return Checked(len(scenarios), total, right, told, silent, wrong, whole)


def check_outfit(file: str) -> Checked:
    """부를 일, 찾는 조건, 예산, 고정하고 풀 것이 모두 정답과 같아야 맞은 것이다.

    상품이 없으니 "이 바지"를 바지로 알아들었는지까지만 본다.
    """
    scenarios = json.loads(Path(__file__).with_name(file).read_text())
    total: Counter[str] = Counter()
    right: Counter[str] = Counter()
    told = whole = 0
    silent = []
    wrong: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    asks: list[Callable[[], Heard]] = []
    for scenario in scenarios:
        before, tool = SearchConditions(), Tool.PRODUCTS
        budget: int | None = None
        for turn in scenario["turns"]:
            asks.append(partial(understand, turn["said"], before, tool, budget))
            if "after" in turn:
                before = SearchConditions.model_validate(turn["after"])
            tool, budget = Tool(turn["tool"]), turn.get("budget")
    answers = iter(each(asks))
    for scenario in scenarios:
        before = SearchConditions()
        kept: int | None = None  # 앞의 예산
        missed = len(wrong)
        for turn in scenario["turns"]:
            heard = next(answers)
            change = heard.outfit
            left = None if change.reset or change.unlimited else kept
            found = {
                "tool": heard.tool,
                "after": filled(heard.conditions),
                "budget": change.budget or left,
                "pin": sorted(map(pointed, change.pin)),
                "release": sorted(change.release),
            }
            if "after" in turn:
                before = SearchConditions.model_validate(turn["after"])
            tool, kept = Tool(turn["tool"]), turn.get("budget")
            asked = OutfitChange.model_validate(
                {name: turn.get(name, []) for name in ("pin", "release")}
            )
            expected = {
                "tool": tool,
                "after": filled(before),
                "budget": kept,
                "pin": sorted(map(pointed, asked.pin)),
                "release": sorted(asked.release),
            }
            total[turn["kind"]] += 1
            if found == expected:
                right[turn["kind"]] += 1
            else:
                differ = [name for name in expected if found[name] != expected[name]]
                wrong.append(
                    (
                        turn["said"],
                        {name: expected[name] for name in differ},
                        {name: found[name] for name in differ} | failed(heard),
                    )
                )
            if turn.get("told"):
                told += 1
                if not (heard.unused or heard.failed):
                    silent.append(turn["said"])
        whole += len(wrong) == missed
    return Checked(len(scenarios), total, right, told, silent, wrong, whole)


def check_tools(file: str) -> Checked:
    """부를 일, 화장품 조건, 자세히 볼 상품, 상품을 찾는 조건이 모두 정답과 같아야 맞은 것이다."""
    turns = [
        turn
        for scenario in json.loads(Path(__file__).with_name(file).read_text())
        for turn in scenario["turns"]
    ]
    total: Counter[str] = Counter()
    right: Counter[str] = Counter()
    silent = []
    wrong: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    # 말마다 앞의 상태(before)를 적어 둬서 서로 이어지지 않는다
    asks: list[Callable[[], Heard]] = [
        partial(
            understand,
            turn["said"],
            SearchConditions.model_validate(turn.get("before", {})),
            Tool(turn.get("now", "products")),
        )
        for turn in turns
    ]
    for turn, heard in zip(turns, each(asks), strict=True):
        begun = Conditions.model_validate(turn.get("had", {}))
        applied = apply_cosmetics(begun, [*heard.cosmetics])
        found = {
            "tool": heard.tool,
            "after": filled(heard.conditions),
            "cosmetics": shelf(applied.conditions),
            "detail": heard.detail and pointed(heard.detail),
        }
        thing = turn.get("detail")
        expected = {
            "tool": Tool(turn["tool"]),
            "after": filled(
                SearchConditions.model_validate(
                    turn.get("after", turn.get("before", {}))
                )
            ),
            "cosmetics": shelf(
                Conditions.model_validate(turn.get("cosmetics", turn.get("had", {})))
            ),
            "detail": None if thing is None else pointed(Thing.model_validate(thing)),
        }
        total[turn["kind"]] += 1
        if found == expected:
            right[turn["kind"]] += 1
        else:
            differ = [name for name in expected if found[name] != expected[name]]
            wrong.append(
                (
                    turn["said"],
                    {name: expected[name] for name in differ},
                    {name: found[name] for name in differ} | failed(heard),
                )
            )
        if turn.get("told") and not (heard.unused or heard.failed or applied.unknown):
            silent.append(turn["said"])
    told = sum(bool(turn.get("told")) for turn in turns)
    return Checked(
        len(turns), total, right, told, silent, wrong, len(turns) - len(wrong)
    )


def shelf(conditions: Conditions) -> dict[str, Any]:
    found = conditions.model_dump(mode="json", exclude_defaults=True)
    return {
        name: sorted(value) if isinstance(value, list) else value
        for name, value in found.items()
        if value
    }


def pointed(thing: Thing) -> tuple[str, str, str]:
    part = SORTS[thing.kind].part if thing.kind else thing.part
    return part or "", thing.kind or "", thing.color or ""


TURN = Lock()


def patient(
    real: Callable[..., llm.Answer],
) -> Callable[..., llm.Answer]:
    """GAP초에 하나씩 보내고, 붐벼서 거절당하면 기다렸다 다시 보낸다.

    답이 온 것의 시간과 토큰을 적는다. 기다린 시간은 넣지 않는다.
    """

    def ask(*args: Any, **more: Any) -> llm.Answer:
        for left in reversed(range(TRIES)):
            with TURN:
                time.sleep(GAP)
            started = time.perf_counter()
            try:
                answer = real(*args, **more)
            except ClientError as failure:
                code = failure.response["Error"]["Code"]
                ERRORS[code] += 1
                if not left or code != "ThrottlingException":
                    raise
                time.sleep(WAIT)
            except Exception as failure:
                ERRORS[type(failure).__name__] += 1
                raise
            else:
                seconds = time.perf_counter() - started
                CALLS.append(Call(seconds, answer.input_tokens, answer.output_tokens))
                return answer
        raise AssertionError

    return ask


def main() -> None:
    if name := listen.model():
        print(f"# {name}")
        limit = listen.TIMEOUT
        # 한 번 부르는 시간 제한은 서비스와 같다. 붐벼서 기다린 시간만 봐준다
        real = llm.ask
        llm.ask = patient(partial(_with_limit, real, limit))
        listen.TIMEOUT = 600
    only = sys.argv[1:]
    for files, count, kinds in (
        (FILES, check, KINDS),
        (OUTFIT_FILES, check_outfit, OUTFIT_KINDS),
        (TOOL_FILES, check_tools, TOOL_KINDS),
        (TASTE_FILES, check_tools, TASTE_KINDS),
    ):
        for title, file in files.items():
            if not only or file in only:
                show(title, count(file), kinds)
    if name and CALLS:
        cost(name)


def _with_limit(
    real: Callable[..., llm.Answer], limit: float, *args: Any, **more: Any
) -> llm.Answer:
    return real(*args, **more | {"timeout": limit})


def cost(name: str) -> None:
    seconds = sorted(call.seconds for call in CALLS)
    tokens = [
        statistics.mean(getattr(call, side) for call in CALLS)
        for side in ("input_tokens", "output_tokens")
    ]
    print(f"\n## 말 하나의 시간과 비용: {len(CALLS)}번\n")
    print(
        f"가운데 {statistics.median(seconds):.2f}초,"
        f" 95% {seconds[int(len(seconds) * 0.95)]:.2f}초, 가장 긴 것 {seconds[-1]:.2f}초"
    )
    print(f"토큰 평균: 입력 {tokens[0]:.0f}, 출력 {tokens[1]:.0f}")
    if price := PRICES.get(name):
        dollars = sum(n * p for n, p in zip(tokens, price, strict=True)) / 1_000_000
        print(f"말 하나 ${dollars:.5f}, 천 번 ${dollars * 1000:.2f}")
    print(f"답을 받지 못한 것: {dict(ERRORS)}")


def show(name: str, done: Checked, kinds: dict[str, str]) -> None:
    print(f"\n## {name}: {done.scenarios}개, 말 {done.total.total()}개\n")
    print("| 한 말 | 맞음 | 전체 | 정확도 |")
    print("| --- | --- | --- | --- |")
    for kind, label in kinds.items():
        right, total = done.right[kind], done.total[kind]
        if not total:
            continue
        print(f"| {label} | {right} | {total} | {right / total:.0%} |")
    right, total = done.right.total(), done.total.total()
    print(f"| 모두 | {right} | {total} | {right / total:.0%} |")
    print(f"처음부터 끝까지 맞은 시나리오: {done.whole}/{done.scenarios}")
    print(f"못 썼다고 알려야 하는 말 {done.told}개 중 알리지 않음: {done.silent}")
    print("틀린 것:")
    for said, expected, found in done.wrong:
        print(f"- {said}\n    정답: {expected}\n    읽음: {found}")


if __name__ == "__main__":
    main()
