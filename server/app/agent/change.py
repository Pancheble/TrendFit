"""대화로 조건을 고치는 방법. 해석기는 `Change`만 답하고, 고치는 일은 코드가 한다.

상품을 찾는 조건은 말로 찾기와 같고(search/reader.py의 `SearchConditions`) `apply`가 고친다.
코디를 부르는 조건은 `OutfitConditions`이고 outfit.py가 고친다. 화장품의 성분 조건은
성분으로 찾기(cosmetics/conditions.py)와 같고 거기의 `apply`가 고친다. 셋은 섞이지 않는다.
"""

from enum import StrEnum
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import Field, model_validator

from app.contract import Category, ColorName, ContractModel, categories_of
from app.cosmetics.conditions import Change as CosmeticChange
from app.outfit.compose import PARTS
from app.outfit.listen import KINDS, Kind
from app.search.reader import LONGEST, SearchConditions


class Tool(StrEnum):
    """대화가 부를 수 있는 일. 여기에 없는 이름은 형식에서 걸러진다.

    모두 읽기만 한다. router.py의 `chat`에서 부른다.
    """

    PRODUCTS = "products"
    OUTFIT = "outfit"
    COSMETICS = "cosmetics"  # 성분과 피부 타입으로 화장품을 찾는다
    DETAIL = "detail"  # 화면의 상품 하나를 자세히 본다. 조건은 바뀌지 않는다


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


Budget = Annotated[int, Field(ge=1, le=1_000_000_000)]


class OutfitConditions(ContractModel):
    """코디를 부르는 조건. 상품을 찾는 조건과 따로 이어진다."""

    pinned: Annotated[tuple[UUID, ...], Field(max_length=len(PARTS))] = ()
    budget: Budget | None = None  # 고정한 상품까지 더한 총액


class Thing(ContractModel):
    """말로 가리킨 상품("이 바지"). 어느 상품인지는 코드가 찾는다(outfit.py의 `change`).

    해석기는 상품을 보지 못해서 ID로 답할 수 없다. 모두 비어 있으면 "이거"다.
    """

    part: Category | None = None
    kind: Kind | None = None
    color: ColorName | None = None

    @model_validator(mode="after")
    def of_part(self) -> Self:
        if self.kind and self.part not in (None, KINDS[self.kind].part):
            raise ValueError("부위와 종류가 맞지 않아요")
        return self


class OutfitChange(ContractModel):
    """코디의 조건에서 바꿀 것. 처음부터 → 고정 풀기 → 고정하기 순서로 고친다."""

    reset: bool = False
    release: tuple[Category, ...] = ()  # "재킷 고정 풀어 줘". 모든 부위면 다 푼다
    pin: Annotated[tuple[Thing, ...], Field(max_length=len(PARTS))] = ()
    unlimited: bool = False  # "예산은 상관없어"
    budget: Budget | None = None

    @model_validator(mode="after")
    def one_budget(self) -> Self:
        if self.unlimited and self.budget is not None:
            raise ValueError("예산을 없애면서 정하라고 했어요")
        return self


SAME = OutfitChange()


class Change(ContractModel):
    """한 말로 바꿀 것. 처음부터 → 지우기 → 빼기 → 바꾸기 → 더하기 순서로 고친다.

    tool이 코디면 outfit만, 화장품이면 cosmetics만, 상세면 detail만, 상품 찾기면 나머지만 쓴다.
    """

    tool: Tool = Tool.PRODUCTS
    outfit: OutfitChange = SAME
    cosmetics: Annotated[tuple[CosmeticChange, ...], Field(max_length=20)] = ()
    detail: Thing | None = None  # "이 바지 자세히 보여 줘"
    reset: bool = False
    clear: tuple[Group, ...] = ()  # "가격 제한은 없애 줘"
    remove: SearchConditions = NOTHING  # "남색은 빼 줘"
    replace: SearchConditions = NOTHING  # "검정으로 바꿔 줘"
    add: SearchConditions = NOTHING  # "검정도 보여 줘"
    # 조건으로 쓰지 못한 말. 사람이 한 말에 그대로 있어야 한다
    unused: tuple[Annotated[str, Field(max_length=LONGEST)], ...] = ()

    @model_validator(mode="after")
    def of_tool(self) -> Self:
        """부르지 않은 도구의 조건을 고치라고 하면 답을 버린다."""
        edits = (self.remove, self.replace, self.add) != (NOTHING,) * 3
        asked = {
            Tool.PRODUCTS: edits or self.reset or bool(self.clear),
            Tool.OUTFIT: self.outfit != SAME,
            Tool.COSMETICS: bool(self.cosmetics),
            Tool.DETAIL: self.detail is not None,
        }
        if any(asked[tool] for tool in Tool if tool is not self.tool):
            raise ValueError("부르지 않은 도구의 조건을 고치라고 했어요")
        if self.tool is Tool.DETAIL and self.detail is None:
            raise ValueError("어느 상품인지 말하지 않았어요")
        return self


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
    gone = {part for shelf in remove["categories"] for part in categories_of(shelf)}
    now["kinds"] = [k for k in now["kinds"] if KINDS[k].part not in gone]
    now["categories"] = _outside(now["categories"], gone)
    now |= {n: None for n in PRICES if now[n] is not None and now[n] == remove[n]}
    now["text"] = " ".join(_without(now["text"].split(), remove["text"].split()))

    # 종류는 카테고리와 더 좁은 종류를 하나로 본다. "상의"를 "니트"로 바꾸면 상의는 지운다
    for names in FIELDS.values():
        if names != PRICES and any(replace[name] for name in names):
            now |= {name: replace[name] for name in names}
    # "상의도 보여 줘"는 니트만 보던 것을 넓힌다
    wide = [{*categories_of(shelf)} for shelf in add["categories"]]
    wider = {c for each in wide if not each & _parts(add["kinds"]) for c in each}
    now["kinds"] = [kind for kind in now["kinds"] if KINDS[kind].part not in wider]
    for name in LISTS:
        now[name] = [*_without(now[name], add[name]), *add[name]]
    said = add["text"].split()
    now["text"] = " ".join([*_without(now["text"].split(), said), *said])
    # 좁은 종류가 있으면 그 카테고리는 뜻이 없다
    now["categories"] = [
        shelf
        for shelf in now["categories"]
        if not {*categories_of(shelf)} & _parts(now["kinds"])
        # 뷰티를 보면 립은 이미 들어 있다
        and not any(
            {*categories_of(shelf)} < {*categories_of(one)} for one in now["categories"]
        )
    ]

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


def _outside(shelves: Any, gone: set[Category]) -> list[Any]:
    """ "뷰티는 빼 줘"는 립도 뺀다."""
    return [shelf for shelf in shelves if not {*categories_of(shelf)} <= gone]


def _parts(kinds: list[Kind]) -> set[Category]:
    return {KINDS[kind].part for kind in kinds}
