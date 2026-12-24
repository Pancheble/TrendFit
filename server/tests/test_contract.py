from typing import Any

import pytest
from pydantic import ValidationError

from app.contract import Attributes, StyleItem

NAVY = {"name": "navy", "l": 20, "a": 2, "b": -18}


@pytest.mark.parametrize(
    "wrong",
    [
        {"category": "우주복"},
        {"category": None},
        {"color": NAVY | {"name": "남색 비슷한 색"}},
        {"color": NAVY | {"l": 101}},
        {"color": NAVY | {"a": float("nan")}},
        {"fit": "아주 큼"},
        {"pattern": "호피"},
        {"length": "무릎쯤"},
        {"materials": ["wool", "비브라늄"]},
        {"moods": ["멋짐"]},
        {"season": "winter"},
    ],
    ids=str,
)
def test_잘못된_공통_속성은_거절된다(wrong: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Attributes.model_validate({"category": "outer"} | wrong)


def test_임베딩은_비워_둘_수_있지만_모델_이름_없이는_넣을_수_없다() -> None:
    item = {
        "product_id": "00000000-0000-4000-8000-000000000001",
        "attributes": {"category": "outer"},
    }
    assert StyleItem.model_validate(item).embeddings == ()
    with pytest.raises(ValidationError):
        StyleItem.model_validate(item | {"embeddings": [{"vector": [0.1]}]})
