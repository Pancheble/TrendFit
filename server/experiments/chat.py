"""대화로 조건을 더하고, 바꾸고, 지우는 말을 얼마나 맞게 읽는지 센다(#66).

    uv run python -m experiments.chat

코디를 부르는 말(#104)은 상품을 찾는 말과 섞어 따로 센다. 시나리오와 정답은 chat_scenarios.json에 있다. 해석기를 만들기 전에 정했다. DB와 검색
엔진은 쓰지 않고, 지금 끼워진 해석기(app/agent/listen.py의 `ask`)만 부른다.

- 한 말 뒤의 조건 전체가 정답과 같아야 맞은 것이다. 하나라도 더 있거나 빠지면 틀린 것이다.
- 다음 말은 정답의 조건에서 이어 간다. 앞에서 틀린 것이 뒤의 점수까지 깎지 않게 한다.
- 조건으로 쓰지 못한 말이 있는 차례(`told`)는, 못 썼다고 알렸는지도 따로 센다.
"""

import json
from collections import Counter
from pathlib import Path
from typing import Any, NamedTuple

from app.agent.change import OutfitChange, Thing, Tool
from app.agent.listen import understand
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


def check(file: str) -> Checked:
    scenarios = json.loads(Path(__file__).with_name(file).read_text())
    total: Counter[str] = Counter()
    right: Counter[str] = Counter()
    told = whole = 0
    silent = []
    wrong: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    for scenario in scenarios:
        before = SearchConditions()
        missed = len(wrong)
        for turn in scenario["turns"]:
            heard = understand(turn["said"], before)
            before = SearchConditions.model_validate(turn["after"])
            expected, found = filled(before), filled(heard.conditions)
            total[turn["kind"]] += 1
            if found == expected:
                right[turn["kind"]] += 1
            else:
                wrong.append((turn["said"], expected, found))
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
    for scenario in scenarios:
        before, tool = SearchConditions(), Tool.PRODUCTS
        budget: int | None = None
        missed = len(wrong)
        for turn in scenario["turns"]:
            heard = understand(turn["said"], before, tool, budget)
            change = heard.outfit
            left = None if change.reset or change.unlimited else budget
            found = {
                "tool": heard.tool,
                "after": filled(heard.conditions),
                "budget": change.budget or left,
                "pin": sorted(map(pointed, change.pin)),
                "release": sorted(change.release),
            }
            if "after" in turn:
                before = SearchConditions.model_validate(turn["after"])
            tool, budget = Tool(turn["tool"]), turn.get("budget")
            asked = OutfitChange.model_validate(
                {name: turn.get(name, []) for name in ("pin", "release")}
            )
            expected = {
                "tool": tool,
                "after": filled(before),
                "budget": budget,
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
                        {name: found[name] for name in differ},
                    )
                )
            if turn.get("told"):
                told += 1
                if not (heard.unused or heard.failed):
                    silent.append(turn["said"])
        whole += len(wrong) == missed
    return Checked(len(scenarios), total, right, told, silent, wrong, whole)


def pointed(thing: Thing) -> tuple[str, str, str]:
    part = SORTS[thing.kind].part if thing.kind else thing.part
    return part or "", thing.kind or "", thing.color or ""


def main() -> None:
    for name, file in FILES.items():
        show(name, check(file), KINDS)
    for name, file in OUTFIT_FILES.items():
        show(name, check_outfit(file), OUTFIT_KINDS)


def show(name: str, done: Checked, kinds: dict[str, str]) -> None:
    print(f"\n## {name}: {done.scenarios}개, 말 {done.total.total()}개\n")
    print("| 한 말 | 맞음 | 전체 | 정확도 |")
    print("| --- | --- | --- | --- |")
    for kind, label in kinds.items():
        right, total = done.right[kind], done.total[kind]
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
