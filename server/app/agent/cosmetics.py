"""대화에서 화장품 찾기. 성분으로 찾기(app/cosmetics)를 그대로 부른다.

성분이 들었는지는 거기서 전성분 표로만 확인한다. 여기서는 맞는 것이 없을 때 무엇을 풀면
나오는지만 본다.
"""

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.cosmetics.conditions import Change, Conditions
from app.cosmetics.names import TERMS
from app.cosmetics.recommend import recommend
from app.cosmetics.router import TurnOut, converse


class CosmeticOption(BaseModel):
    """조건 하나를 푸는 방법. 풀면 화장품이 나오는 것만 있다."""

    label: str  # 푸는 조건
    conditions: Conditions  # 고르면 이대로 다시 보낸다
    total: int


class ChatCosmetics(BaseModel):
    found: TurnOut
    options: list[CosmeticOption] = []
    empty: bool = False  # 전성분을 확인한 화장품이 아예 없다. 조건을 풀어도 소용없다


# 뷰티 안의 제품. 분류 이름이 아니다. 화면의 cosmeticLabels와 같다
KINDS = {"skincare": "피부 제품", "lip": "립 제품", "haircare": "머리 제품"}


def find(
    session: Session, before: Conditions, changes: list[Change], offset: int
) -> ChatCosmetics:
    found = converse(session, before, changes, offset)
    if found.total:
        return ChatCosmetics(found=found)
    options = _looser(session, found.conditions)
    return ChatCosmetics(
        found=found,
        options=options,
        empty=not options and recommend(session, Conditions()).total == 0,
    )


def _looser(session: Session, conditions: Conditions) -> list[CosmeticOption]:
    """하나씩 풀어 실제로 찾아본다. 피부 타입은 순서에만 쓰여서 풀어도 늘지 않는다."""
    tries: list[tuple[str, Conditions]] = []
    if conditions.category:
        looser = conditions.model_copy(update={"category": None})
        tries.append((KINDS[conditions.category], looser))
    for name, said in (("include", "넣기"), ("exclude", "빼기")):
        keys: list[str] = getattr(conditions, name)
        for key in keys:
            left = [one for one in keys if one != key]
            looser = conditions.model_copy(update={name: left})
            tries.append((f"{TERMS[key].name} {said}", looser))
    # ponytail: 하나마다 다시 찾는다. 성분을 스무 개씩 넣으면 마흔 번쯤이다. 느리면
    # recommend에서 수만 세게 한다
    return [
        CosmeticOption(label=label, conditions=looser, total=total)
        for label, looser in tries
        if (total := recommend(session, looser).total)
    ]
