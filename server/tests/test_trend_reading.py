"""사진에서 읽은 옷을 세는 규칙(experiments.trend_looks). 모델은 부르지 않는다."""

import json
from pathlib import Path
from typing import Any

import pytest

from experiments import trend_looks


@pytest.mark.parametrize(
    ("panel", "yes", "no"),
    [
        ({"bottom": "white fur-like mini skirt"}, {"mini_skirt"}, {"midi_long_skirt"}),
        ({"bottom": "black pleated skirt"}, {"mini_skirt", "midi_long_skirt"}, set()),
        ({"bottom": "blue jeans"}, {"wide_jeans", "skinny_jeans"}, {"wide_pants"}),
        ({"bottom": "gray sweatpants"}, {"wide_pants"}, {"slim_pants"}),
        ({"shoes": "gray long boots"}, {"long_boots"}, {"ankle_boots"}),
        ({"shoes": "brown leather boots"}, {"long_boots", "ankle_boots"}, {"heels"}),
        ({"outer": "black long coat"}, {"long_coat"}, {"padding", "fur"}),
        ({"outer": "black puffer jacket"}, {"padding"}, {"long_coat"}),
        ({"outer": None, "shoes": None}, set(), set(trend_looks.WEARS)),
    ],
)
def test_설명이_막는_종류만_뺀다(
    panel: dict[str, Any], yes: set[str], no: set[str]
) -> None:
    found = trend_looks.possible(panel)
    assert yes <= found
    assert not no & found


def test_두_번의_읽기가_모두_맞다고_한_옷만_센다(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = tmp_path / "kinds.jsonl"
    monkeypatch.setattr(trend_looks, "KINDS_READ", saved)
    monkeypatch.setattr(trend_looks, "scene", lambda post, place: None)
    asked = []

    def ask(image: object, prompt: str) -> dict[str, Any]:
        asked.append(prompt)
        return {
            "bottom": {"look": "mini skirt", "kind": "mini_skirt"},
            "outer": {"look": "black quilted coat", "kind": "long_padding"},
            "shoes": None,
        }

    monkeypatch.setattr(trend_looks, "ask", ask)
    post = {"url": "a"}
    for _ in range(2):  # 다시 돌리면 남겨 둔 답을 쓴다
        # 첫 번째 읽기는 치마의 종류를 빠뜨렸고, 겉옷은 패딩이 아니라고 했다
        panel = {
            "place": 0,
            "bottom": "white mini skirt",
            "outer": "black wool coat",
            "kinds": ["fur"],
        }
        trend_looks.confirm([post], {"a": [panel]})
        assert panel["kinds"] == ["mini_skirt"]
    assert asked == [trend_looks.KIND_PROMPT]
    assert json.loads(saved.read_text())["url"] == "a"
