"""대화로 조건을 고치는 방법. 해석기는 `Change`만 답하고, 고치는 일은 `apply`가 한다.

조건의 형식은 말로 찾기와 같다(search/reader.py의 `SearchConditions`).
"""

from enum import StrEnum
from typing import Annotated, Any

from pydantic import Field

from app.contract import Category, ContractModel
from app.outfit.listen import KINDS, Kind
from app.search.reader import LONGEST, SearchConditions


class Tool(StrEnum):
    """대화가 부를 수 있는 일. 여기에 없는 이름은 형식에서 걸러진다.

    모두 읽기만 한다. 코디(#104)와 화장품 추천은 여기에 이름을 더하고 router.py의
    `chat`에서 부른다.
    """

    PRODUCTS = "products"


class Group(StrEnum):
    """함께 지우고 함께 푸는 조건."""

    TYPE = "type"
    COLOR = "color"
    PRICE = "price"
    FIT = "fit"
    PATTERN = "pattern"
    LENGTH = "length"
    MATERIAL = "material"
    MOOD = "mood"
    TEXT = "text"


FIELDS: dict[Group, tuple[str, ...]] = {
    Group.TYPE: ("categories", "kinds"),
    Group.COLOR: ("colors",),
    Group.PRICE: ("min_price", "max_price"),
    Group.FIT: ("fits",),
    Group.PATTERN: ("patterns",),
    Group.LENGTH: ("lengths",),
    Group.MATERIAL: ("materials",),
    Group.MOOD: ("moods",),
    Group.TEXT: ("text",),
}
PRICES = FIELDS[Group.PRICE]
LISTS = [
    name
    for group, names in FIELDS.items()
    for name in names
    if group not in (Group.PRICE, Group.TEXT)
]
NOTHING = SearchConditions()


class Change(ContractModel):
    """한 말로 바꿀 것. 처음부터 → 지우기 → 빼기 → 바꾸기 → 더하기 순서로 고친다."""

    tool: Tool = Tool.PRODUCTS
    reset: bool = False
    clear: tuple[Group, ...] = ()  # "가격 제한은 없애 줘"
    remove: SearchConditions = NOTHING  # "남색은 빼 줘"
    replace: SearchConditions = NOTHING  # "검정으로 바꿔 줘"
    add: SearchConditions = NOTHING  # "검정도 보여 줘"
    # 조건으로 쓰지 못한 말. 사람이 한 말에 그대로 있어야 한다
    unused: tuple[Annotated[str, Field(max_length=LONGEST)], ...] = ()


def apply(before: SearchConditions, change: Change) -> SearchConditions:
    """확인하고 고친다. 앞뒤가 맞지 않으면 ValueError이고 아무것도 고치지 않는다."""
    now = (NOTHING if change.reset else before).model_dump()
    remove, replace, add = (
        part.model_dump() for part in (change.remove, change.replace, change.add)
    )
    for name in LISTS:
        if set(remove[name]) & {*replace[name], *add[name]}:
            raise ValueError("빼면서 넣으라고 했어요")

    for group in change.clear:
        now |= {name: getattr(NOTHING, name) for name in FIELDS[group]}

    for name in LISTS:
        now[name] = _without(now[name], remove[name])
    # "상의는 빼 줘"는 니트도 뺀다
    now["kinds"] = [
        k for k in now["kinds"] if KINDS[k].part not in remove["categories"]
    ]
    now |= {n: None for n in PRICES if now[n] is not None and now[n] == remove[n]}
    now["text"] = " ".join(_without(now["text"].split(), remove["text"].split()))

    # 종류는 카테고리와 더 좁은 종류를 하나로 본다. "상의"를 "니트"로 바꾸면 상의는 지운다
    for names in FIELDS.values():
        if names != PRICES and any(replace[name] for name in names):
            now |= {name: replace[name] for name in names}
    # "상의도 보여 줘"는 니트만 보던 것을 넓힌다
    wider = set(add["categories"]) - _parts(add["kinds"])
    now["kinds"] = [kind for kind in now["kinds"] if KINDS[kind].part not in wider]
    for name in LISTS:
        now[name] = [*_without(now[name], add[name]), *add[name]]
    said = add["text"].split()
    now["text"] = " ".join([*_without(now["text"].split(), said), *said])
    # 좁은 종류가 있으면 그 카테고리는 뜻이 없다
    now["categories"] = _without(now["categories"], _parts(now["kinds"]))

    given = {
        n: v for part in (replace, add) for n in PRICES if (v := part[n]) is not None
    }
    now |= given
    low, high = (now[name] for name in PRICES)
    if low is not None and high is not None and low > high and len(given) == 1:
        # 한쪽만 말해서 범위가 뒤집히면 방금 말한 쪽을 믿는다
        now |= {name: None for name in PRICES if name not in given}
    return SearchConditions.model_validate(now)


def _without(values: Any, gone: Any) -> list[Any]:
    return [value for value in values if value not in gone]


def _parts(kinds: list[Kind]) -> set[Category]:
    return {KINDS[kind].part for kind in kinds}
