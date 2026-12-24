"""사람의 말을 조건의 변화로 바꾼다.

**지금은 정해 둔 말만 알아듣는 예시다.** LLM이 생기면(#66) `understand`만 바꿔 끼운다.
어느 쪽이든 `Change`만 만들고, 성분이 들었는지는 전성분 표로 확인한다.

한국어는 "향료 빼고"처럼 할 일이 뒤에 온다. 앞에서부터 읽으며 성분을 모아 두었다가
"빼고, 넣어"를 만나면 모아 둔 것에 붙인다. 알아듣지 못한 말은 버리지 않고 돌려준다.
"에센셜오일도 빼 줘"를 모르는 채로 넘어가면 뺀 줄 알게 된다.
"""

import re
from typing import NamedTuple

from app.contract import Category
from app.cosmetics.conditions import Change, Op, SkinType
from app.cosmetics.names import find_term

RESET = re.compile(
    r"처음부터|초기화|다시\s*시작|조건.{0,4}(?:다|모두|전부)\s*(?:지워|빼)"
)
# 붙여 쓴 "향료빼고"를 띄운다
STUCK = re.compile(
    r"(?<=[가-힣A-Za-z0-9])(?=빼|뺀|제외|말고|없는|없이|넣|들어간|포함|프리)"
)
# 위에서부터 먼저 맞는 것으로 본다
ACTIONS = (
    (Op.FORGET, re.compile(r"상관|괜찮|취소|지워|빼지|없어도|있어도")),
    (Op.EXCLUDE, re.compile(r"빼|뺀|뺄|제외|말고|없|프리|싫|피하|피할|넣지")),
    (Op.INCLUDE, re.compile(r"넣|든|들어|있는|있으|있었|포함|추가|원해|필요")),
)
REQUEST = re.compile(r"줘|주세요|보여|찾아|추천|골라|알려")  # "세라마이드로 찾아 줘"
ENDING = re.compile(
    r"(?:이랑|랑|하고|과|와|은|는|이|가|을|를|도|만|의|으로|로|까지|에"
    r"|이야|야|이에요|예요|인데|이고|이면)$"
)
SKIN = {
    "건성": SkinType.DRY,
    "지성": SkinType.OILY,
    "복합성": SkinType.COMBINATION,
    "민감성": SkinType.SENSITIVE,
    "민감": SkinType.SENSITIVE,
}
KINDS = {
    **dict.fromkeys(
        ("스킨케어", "크림", "로션", "세럼", "에센스", "토너", "앰플"),
        Category.SKINCARE,
    ),
    **dict.fromkeys(("립", "립스틱", "틴트", "립밤"), Category.LIP),
    **dict.fromkeys(("헤어케어", "샴푸", "트리트먼트", "린스"), Category.HAIRCARE),
}
FILLER = frozenset(
    re.split(
        r"\s+",
        "피부 타입 피부타입 화장품 제품 상품 성분 거 것 걸 게 건 그리고 또 좀 더 이제 그럼"
        " 나 난 내 저 전 제 나는 저는 내가 제가 그 이 다른 돼 되 해 마 말 안 그냥 혹시",
    )
)
LONGEST = 4  # "Sodium Lauryl Ether Sulfate"처럼 여러 낱말로 된 이름


class Heard(NamedTuple):
    changes: list[Change]
    unknown: list[str]  # 알아듣지 못한 말


def understand(said: str) -> Heard:
    if RESET.search(said):
        return Heard([Change(op=Op.RESET)], [])
    words = re.sub(r"[,.!?~]", " ", STUCK.sub(" ", said)).split()
    changes: list[Change] = []
    unknown: list[str] = []
    waiting: list[str] = []  # 할 일을 기다리는 성분
    unclear: list[str] = []
    negative = skin_said = kind_said = False
    at = 0
    while at < len(words):
        term, used = _term(words[at:])
        if term:
            waiting.append(term)
            at += used
            continue
        word = words[at]
        at += 1
        bare = ENDING.sub("", word)
        if word.startswith("무") and (term := _term([word[1:]])[0]):  # 무알코올
            changes.append(Change(op=Op.EXCLUDE, value=term))
        elif bare in SKIN:
            changes.append(Change(op=Op.SKIN_TYPE, value=SKIN[bare]))
        elif bare in KINDS:
            changes.append(Change(op=Op.CATEGORY, value=KINDS[bare]))
            kind_said = True
            continue
        elif action := _action(word, negative):
            if action is Op.FORGET and skin_said and not waiting:
                changes.append(Change(op=Op.SKIN_TYPE))
            if action is Op.EXCLUDE and kind_said and not waiting:
                # "립은 말고". 종류를 빼는 조건은 없다. 고른 것으로 알아들으면 거꾸로다
                changes.pop()
                unknown.append(f"{words[at - 2]} {word}")
            changes += [Change(op=action, value=term) for term in waiting]
            unknown += unclear
            waiting, unclear, negative, skin_said = [], [], False, False
        elif REQUEST.search(word):
            changes += [Change(op=Op.INCLUDE, value=term) for term in waiting]
            unknown += unclear
            waiting, unclear = [], []
        elif word == "안":  # 안 들어간
            negative = True
        elif bare in FILLER or word in FILLER:
            skin_said = skin_said or bare in ("피부", "타입", "피부타입")
        else:
            unclear.append(bare)
        kind_said = False
    # 넣을지 뺄지 말하지 않은 성분은 짐작하지 않는다
    return Heard(changes, [*unknown, *unclear, *waiting])


def _term(words: list[str]) -> tuple[str | None, int]:
    """앞에서부터 가장 긴 성분 이름과, 그 이름이 쓴 낱말 수."""
    for used in range(min(LONGEST, len(words)), 0, -1):
        name = " ".join(words[:used])
        if found := find_term(name) or find_term(ENDING.sub("", name)):
            return found.key, used
    return None, 0


def _action(word: str, negative: bool) -> Op | None:
    action = next((op for op, said in ACTIONS if said.match(word)), None)
    if negative and action is Op.INCLUDE:
        return Op.EXCLUDE
    return Op.FORGET if negative and action is Op.EXCLUDE else action
