"""이어 말하는 조건. 앞에서 말한 조건을 들고, 바뀐 것만 고친다.

말을 `Change`로 바꾸는 일은 listen.py가 한다(지금은 예시이고 #66에서 LLM으로 바꾼다).
확인하고 고치는 일은 `apply`가 한다. 모르는 성분은 추측하지 않고 돌려준다.
"""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.contract import Category
from app.cosmetics.names import find_term


class SkinType(StrEnum):
    """직접 고른 피부 타입. 순서에만 쓰고 상품을 빼지 않는다."""

    DRY = "dry"
    OILY = "oily"
    COMBINATION = "combination"
    SENSITIVE = "sensitive"


Kind = Literal[Category.SKINCARE, Category.LIP, Category.HAIRCARE]
COSMETICS: tuple[Kind, ...] = (Category.SKINCARE, Category.LIP, Category.HAIRCARE)
LIMIT = 20
Terms = Annotated[list[str], Field(max_length=LIMIT)]


class Conditions(BaseModel):
    """include와 exclude에는 names.py의 묶음이나 성분 열쇠를 넣는다."""

    model_config = ConfigDict(extra="forbid")

    category: Kind | None = None
    skin_type: SkinType | None = None
    include: Terms = []
    exclude: Terms = []


class Op(StrEnum):
    INCLUDE = "include"  # 넣을 성분에 더한다
    EXCLUDE = "exclude"  # 뺄 성분에 더한다
    FORGET = "forget"  # 이 성분 조건을 지운다
    CATEGORY = "category"  # value가 없으면 지운다
    SKIN_TYPE = "skin_type"
    RESET = "reset"  # 처음부터 다시


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Op
    value: Annotated[str, Field(max_length=100)] | None = None


class Applied(BaseModel):
    conditions: Conditions
    unknown: list[str]  # 반영하지 않은 말. 모르는 말이거나 LIMIT을 넘은 것이다


def apply(before: Conditions, changes: list[Change]) -> Applied:
    """차례로 고친다. 넣을 성분과 뺄 성분에 같은 것이 있으면 나중에 말한 쪽만 남는다."""
    after = before.model_copy(deep=True)
    unknown: list[str] = []
    for change in changes:
        value = change.value or ""
        match change.op:
            case Op.RESET:
                after = Conditions()
            case Op.CATEGORY:
                kind = next((k for k in COSMETICS if k == value), None)
                if value and kind is None:
                    unknown.append(value)
                else:
                    after.category = kind
            case Op.SKIN_TYPE:
                skin_type = next((s for s in SkinType if s == value), None)
                if value and skin_type is None:
                    unknown.append(value)
                else:
                    after.skin_type = skin_type
            case Op.INCLUDE | Op.EXCLUDE | Op.FORGET:
                term = find_term(value)
                target = after.include if change.op is Op.INCLUDE else after.exclude
                adding = change.op is not Op.FORGET
                if term is None or (
                    adding and term.key not in target and len(target) >= LIMIT
                ):
                    unknown.append(value)
                    continue
                for terms in (after.include, after.exclude):
                    if term.key in terms:
                        terms.remove(term.key)
                if adding:
                    target.append(term.key)
    return Applied(conditions=after, unknown=unknown)
