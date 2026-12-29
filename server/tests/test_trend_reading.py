"""사진에서 읽은 옷을 세는 규칙(experiments.trend_looks). 모델은 부르지 않는다."""

import json
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from app.contract import Attributes, Category, Fit, Length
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


def test_거절한_하의는_검색하지_않고_불확실한_부츠는_기장을_강제하지_않는다() -> None:
    panel = {
        "bottom": "black tights",
        "shoes": "black leather boots",
        "outer": "long coat",
    }
    trend_looks.confirm_panel(
        panel,
        {
            "kinds": ["ankle_boots", "long_coat"],
            "parts": {
                "shoes": {"kind": "ankle_boots", "look": "black ankle boots"},
                "outer": {"kind": "long_coat", "look": "navy wool long coat"},
            },
        },
    )
    assert trend_looks.garments_of(panel) == {
        "outer": "navy wool long coat",
        "shoes": "shoes",
    }
    assert "shoe_kind" not in panel


def test_옛_판독에서_일치한_신발만_종류를_고정한다() -> None:
    panel = {"shoes": "black ankle boots", "bottom": "white mini skirt"}
    trend_looks.confirm_panel(panel, {"kinds": ["ankle_boots", "mini_skirt"]})
    assert panel["shoe_kind"] == "ankle_boots"
    assert trend_looks.garments_of(panel)["bottom"] == "white mini skirt"
    trend_looks.confirm_panel(panel, {"kinds": ["flats", "midi_long_skirt"]})
    assert "shoe_kind" not in panel
    assert trend_looks.garments_of(panel) == {"shoes": "shoes"}


def test_신발_종류가_불확실해도_여름용_신발은_제외한다() -> None:
    matcher = object.__new__(trend_looks.Matcher)
    boots, loafers, sandals = uuid4(), uuid4(), uuid4()
    matcher.catalog = {
        key: (Attributes(category=Category.SHOES), name)
        for key, name in [
            (boots, "앵클부츠"),
            (loafers, "로퍼"),
            (sandals, "여름 샌들"),
        ]
    }
    matcher.shoe_types = {boots: "ankle_boots", loafers: "loafers", sandals: "flats"}
    assert matcher.eligible(boots, None) and matcher.eligible(loafers, None)
    assert not matcher.eligible(sandals, None)
    assert matcher.eligible(boots, "ankle_boots")
    assert not matcher.eligible(loafers, "ankle_boots")
    assert trend_looks.proportions("long wide pants") == (Length.LONG, Fit.OVERSIZED)


def test_영역이_없는_하의는_앞_부위의_색과_모양을_쓰지_않는다() -> None:
    torch = pytest.importorskip("torch")
    matcher = object.__new__(trend_looks.Matcher)
    top, bottom = uuid4(), uuid4()
    matcher.ids = {"top": [top], "bottom": [bottom]}
    matcher.torch = torch
    matcher.catalog = {
        top: (Attributes(category=Category.TOP), "knit"),
        bottom: (Attributes(category=Category.BOTTOM, fit=Fit.SLIM), "trousers"),
    }
    matcher.vectors = {part: torch.tensor([[1.0, 0.0]]) for part in matcher.ids}
    matcher.colors = {part: torch.tensor([[20.0, 0.0, 0.0]]) for part in matcher.ids}
    matcher.usual = {"upper": torch.tensor([0.0, 1.0])}
    matcher.named = lambda part, words: torch.tensor([1.0])  # type: ignore[method-assign]
    details: dict[Any, Any] = {}
    matcher.close(
        {
            "upper": trend_looks.Region(
                torch.tensor([1.0, 0.0]), torch.tensor([10.0, 0.0, 0.0])
            )
        },
        {"top": "knit", "bottom": "wide pants"},
        comparisons=details,
    )
    assert details[top].delta == (10.0, 0.0, 0.0)
    assert details[bottom].visual is None and details[bottom].delta is None
    assert details[bottom].fit_differs


def test_핏이_다르면_바지만_남기고_유행으로_세지_않는다() -> None:
    panel = {"bottom": "black wide pants"}
    trend_looks.confirm_panel(panel, {"kinds": ["slim_pants"]})
    assert not panel["kinds"]
    assert trend_looks.garments_of(panel) == {"bottom": "pants"}
    assert trend_looks.proportions("와이드 데님") == (None, Fit.OVERSIZED)
