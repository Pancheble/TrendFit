"""사람의 말을 조건의 변화로 바꾼다.

**지금은 정해 둔 말만 알아듣는 예시다.** LLM이 생기면(#66) `understand`만 바꿔 끼운다.
어느 쪽이든 `Change`만 만들고, 성분이 들었는지는 전성분 표로 확인한다.

한국어는 "향료 빼고"처럼 할 일이 뒤에 온다. 앞에서부터 읽으며 성분을 모아 두었다가
"빼고, 넣어"를 만나면 모아 둔 것에 붙인다. 이때 "있으면 안 돼", "들어 있는 건 빼 줘"처럼
뒤에 부정이 오면 뜻이 뒤집히니, 다음 성분이 나올 때까지의 서술을 통째로 읽고 정한다.
알아듣지 못한 말은 버리지 않고 돌려준다. "에센셜오일도 빼 줘"를 모르는 채로 넘어가면
뺀 줄 알게 된다.
"""

import re
from typing import NamedTuple

from app.contract import Category, SkinType
from app.cosmetics.conditions import Change, Op
from app.cosmetics.names import find_term

RESET = re.compile(
    r"처음부터|초기화|다시\s*시작|조건.{0,4}(?:다|모두|전부)\s*(?:지워|빼)"
)
# 붙여 쓴 "향료빼고"를 띄운다
STUCK = re.compile(
    r"(?<=[가-힣A-Za-z0-9])(?=빼|뺀|제외|말고|없는|없이|없으|있는|있으|넣|들어간|포함|프리)"
)
# 서술을 띄어쓰기 없이 붙여 놓고 찾는다. 있다는 말(has)에 없다는 말(lack)이나 부정(no)이
# 한 번 붙으면 빼는 것이고, 두 번 붙으면 도로 넣는 것이다
HAS = (
    r"넣|(?<![모든])든(?![지다든])|들(?=어|었)|있|포함|함유|추가|첨가"
    r"|원하|원해|필요"
)
LACK = r"없|빼|뺀|뺄|뺐|빠진|빠지|제외|프리|피하|피할|피해|싫|별로|곤란|금지|말고"
NO = (
    r"지[는도를]?(?:마|말고?|않|못|안)"
    r"|안(?=들|넣|돼|되|된|될|됨|됩|써|쓰|쓴|빼|뺀|든|있|없|포|하|한|할|해|했|맞|원|제외|추|함|피)"
    r"|못(?=써|쓰|쓴|바르|넣|먹)"
)
STANCE = re.compile(f"(?P<has>{HAS})|(?P<lack>{LACK})|(?P<no>{NO})")
# 있든 없든 된다는 말. "있어도 안 돼"는 아니다
PERMIT = re.compile(
    r"상관|(?<!안)괜찮(?!지)|취소|지워|(?:어|아|해|돼|여|빼|가)도(?!안|못|록)"
)
NEEDLESS = re.compile(r"필요[는가도]?(?:없|하지않|치않)")
REFUSE = re.compile(r"안(?:돼|되|된|됨|됩|써|쓰|쓴|맞)|못(?:써|쓰|쓴|바르|먹)")
ASKING = re.compile(r"여부|는지|은지|나요|까요")
# 서술이 시작되는 낱말
STARTS = re.compile(
    rf"{HAS}|{LACK}|{NO}|{PERMIT.pattern}|{NEEDLESS.pattern}|(?:안|못)$"
)
JOINED = re.compile(r"(?:고|며|지만|는데|은데|니까|면서)$")  # 서술이 여기서 끊긴다
# 서술에 섞여도 뜻이 바뀌지 않는 말
PLAIN = re.compile(
    r"(?:않|말[아라]|거|것|건|게|걸|돼|되|된|될|됨|됩|해|하|한|할|했|함|좋|싶|바라|바래|만|쪽|위주|꼭|주|줄|줬|써|쓰|쓴"
    r"|바르|먹|맞|수)"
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
    **dict.fromkeys(("건조", "건조한", "건조해", "건조해서"), SkinType.DRY),
    **dict.fromkeys(("번들거리는", "번들거려", "번들거려서"), SkinType.OILY),
    **dict.fromkeys(("민감한", "예민한", "예민해", "예민해서"), SkinType.SENSITIVE),
}
KINDS = {
    **dict.fromkeys(
        ("스킨케어", "스킨", "기초", "크림", "로션", "세럼", "에센스", "토너", "앰플"),
        Category.SKINCARE,
    ),
    **dict.fromkeys(("립", "립스틱", "틴트", "립밤"), Category.LIP),
    **dict.fromkeys(
        ("헤어케어", "헤어", "샴푸", "트리트먼트", "린스"), Category.HAIRCARE
    ),
}
FILLER = frozenset(
    re.split(
        r"\s+",
        "피부 타입 피부타입 케어 용품 케어용품 화장품 제품 상품 성분 거 것 걸 게 건 그리고 또 좀 더 이제 그럼"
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
    words, breaks = _words(said)
    changes: list[Change] = []
    unknown: list[str] = []
    waiting: list[str] = []  # 할 일을 기다리는 성분
    unclear: list[str] = []
    skin_said = kind_said = False
    led: list[str] = []  # 바로 앞의 "향료 든 크림"에서 크림에 딸린 성분
    at = 0
    while at < len(words):
        term, used = _term(words[at:])
        if term:
            waiting.append(term)
            at += used
            kind_said = False
            continue
        word = words[at]
        bare = ENDING.sub("", word)
        begin, at = at, at + 1
        if free := _free_of(word):
            changes.append(Change(op=Op.EXCLUDE, value=free))
        elif bare in SKIN:
            changes.append(Change(op=Op.SKIN_TYPE, value=SKIN[bare]))
        elif bare in KINDS:
            changes.append(Change(op=Op.CATEGORY, value=KINDS[bare]))
            kind_said = True
            continue
        elif STARTS.match(word):
            at = _end(words, begin, breaks)
            told = words[begin:at]
            action = _action(told, at in breaks and breaks[at] == "?")
            rest = _rest(told)
            before_kind = at < len(words) and ENDING.sub("", words[at]) in KINDS
            if action is Op.INCLUDE and rest and not before_kind:
                action = None  # "있으면 가려워"를 넣어 달라는 말로 읽지 않는다
            if action is Op.FORGET and skin_said and not waiting:
                changes.append(Change(op=Op.SKIN_TYPE))
            if action is Op.EXCLUDE and kind_said and not waiting:
                # "립은 말고". 종류를 빼는 조건은 없다. 고른 것으로 알아들으면 거꾸로다
                changes = changes[: len(changes) - 1 - len(led)]
                unknown += [*led, f"{words[begin - 1]} {word}"]
            if action is None:  # 뜻을 알 수 없으면 조건을 고치지 않고 되묻게 한다
                unknown += waiting
            else:
                changes += [Change(op=action, value=term) for term in waiting]
            unknown += [*unclear, *rest]
            led = waiting if action is Op.INCLUDE and before_kind else []
            waiting, unclear, skin_said, kind_said = [], [], False, False
            continue
        elif REQUEST.search(word):
            changes += [Change(op=Op.INCLUDE, value=term) for term in waiting]
            unknown += unclear
            waiting, unclear = [], []
        elif bare in FILLER or word in FILLER:
            skin_said = skin_said or bare in ("피부", "타입", "피부타입")
        else:
            unclear.append(bare)
        kind_said = False
    # 넣을지 뺄지 말하지 않은 성분은 짐작하지 않는다
    return Heard(changes, [*unknown, *unclear, *waiting])


def _words(said: str) -> tuple[list[str], dict[int, str]]:
    """낱말과, 몇 번째 낱말까지에서 어떤 부호로 끊겼는지."""
    words: list[str] = []
    breaks: dict[int, str] = {}
    for piece in re.split(r"([,.!?~]+(?=\s|$))", STUCK.sub(" ", said)):
        if piece and piece[0] in ",.!?~":
            breaks[len(words)] = "?" if "?" in piece else piece[0]
        else:
            words += re.sub(r"[,.!?~]", " ", piece).split()
    return words, breaks


def _free_of(word: str) -> str | None:
    """무알코올의 알코올."""
    return _term([word[1:]])[0] if word.startswith("무") else None


def _term(words: list[str]) -> tuple[str | None, int]:
    """앞에서부터 가장 긴 성분 이름과, 그 이름이 쓴 낱말 수."""
    for used in range(min(LONGEST, len(words)), 0, -1):
        name = " ".join(words[:used])
        if found := find_term(name) or find_term(ENDING.sub("", name)):
            return found.key, used
    return None, 0


def _end(words: list[str], begin: int, breaks: dict[int, str]) -> int:
    """begin에서 시작한 서술이 끝나는 자리. 다음 성분이나 종류가 나오기 전까지다."""
    for at in range(begin + 1, len(words)):
        last, word = words[at - 1], words[at]
        bare = ENDING.sub("", word)
        if (
            at in breaks
            or (JOINED.search(last) and not word.startswith("싶"))
            or last in ("줘", "주세요")
            or bare in SKIN
            or bare in KINDS
            or _free_of(word)
            or _term(words[at:])[0]
        ):
            return at
    return len(words)


def _action(told: list[str], asked: bool) -> Op | None:
    """서술 전체의 뜻. 넣고 빼는 것이 분명하지 않으면 None이다."""
    text = "".join(told)
    if ASKING.search(text) or (asked and not re.search(r"[줘줄주]", text)):
        return None
    if needless := NEEDLESS.search(
        text
    ):  # "뺄 필요 없어". 앞에 아무 말이 없으면 모른다
        return Op.FORGET if STANCE.search(text[: needless.start()]) else None
    if PERMIT.search(text):
        return Op.FORGET
    found = [(m.lastgroup, m[0]) for m in STANCE.finditer(text)]
    kinds = [kind for kind, _ in found]
    if (len(kinds) - kinds.count("has")) % 2:
        sure = "has" in kinds or "lack" in kinds or REFUSE.match(text)
        return Op.EXCLUDE if sure else None
    if "has" in kinds or ("lack", "없") in found:
        return Op.INCLUDE
    return Op.FORGET if kinds else None  # "빼지 마", "빼면 안 돼"


def _rest(told: list[str]) -> list[str]:
    """서술에서 알아듣지 못한 낱말."""
    return [
        ENDING.sub("", word)
        for word in told
        if not (
            STANCE.search(word)
            or PERMIT.search(word)
            or NEEDLESS.search(word)
            or PLAIN.match(word)
            or REQUEST.search(word)
            or word in ("안", "못")
            or word in FILLER
            or ENDING.sub("", word) in FILLER
        )
    ]
