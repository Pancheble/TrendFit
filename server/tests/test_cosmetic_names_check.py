"""실제 전성분으로 하는 확인이 잘못을 정말 잡는지 본다. 자료는 모두 만든 것이다."""

from typing import Any

import pytest

from app.cosmetics.names import TERMS
from experiments.cosmetic_names import check, differs


def label(text: str, *classes: tuple[str, str]) -> dict[str, Any]:
    return {
        "ingredients_text": text,
        "ingredients": [
            {"text": name, "id": f"en:{theirs}", "is_in_taxonomy": 1}
            for name, theirs in classes
        ],
    }


def test_다른_성분으로_묶은_짝을_찾는다() -> None:
    result = check(
        iter([label("Aqua", ("Aqua", "aqua"), ("PEG-7 Glyceryl Cocoate", "peg-40"))])
    )

    odd = [pair for pair in result.pairs if differs(*pair)]
    assert odd == [("PEG-7 Glyceryl Cocoate", "peg-40")]
    assert not differs("Citric Acid", "e330")  # 식품첨가물 번호는 같은 것이다
    assert not differs("Titanium Dioxide", "ci-77891")


def test_뺀_성분이_든_제품을_찾는다(monkeypatch: pytest.MonkeyPatch) -> None:
    products = [
        label("Water, Isobutylparaben"),
        label("Water, Mica"),
        label("Water, 처음 보는 추출물"),
    ]
    assert check(iter(products)).broken == []
    assert check(iter(products)).shown["parabens"] == 1

    # 묶음에서 빠뜨리면 걸린다
    term = TERMS["parabens"]
    fewer = tuple(i for i in term.ingredients if i != "Isobutylparaben")
    monkeypatch.setitem(TERMS, "parabens", term._replace(ingredients=fewer))
    assert check(iter(products)).broken == [("parabens", "Water, Isobutylparaben")]
