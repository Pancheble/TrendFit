"""대화에서 한 말을 조건의 변화로 읽는 곳. 진짜 모델은 `ask`만 바꿔 끼운다.

**지금은 외부 API를 부르지 않는 예시다.** 낱말과 가격은 말로 찾기의 규칙(search/reader.py)
으로 읽고, 여기서는 그것을 더할지, 바꿀지, 지울지만 가린다.

해석기가 받는 것은 `Asked`뿐이다. DB 연결, 회원, 주문, 상품의 이름과 설명은 넘기지 않는다.
돌려주는 것은 `Change`뿐이고, 형식에 맞지 않거나 늦으면 버리고 조건을 그대로 둔다.
"""

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from enum import Enum, auto
from typing import Any, NamedTuple

from app.agent.change import FIELDS, LISTS, PRICES, Change, Group, Tool, apply
from app.search.reader import TIMEOUT, Reply, SearchConditions, by_rules

logger = logging.getLogger(__name__)


class Asked(NamedTuple):
    """해석기가 볼 수 있는 전부."""

    said: str
    conditions: SearchConditions  # 지금까지의 조건


class Heard(NamedTuple):
    conditions: SearchConditions  # 고친 조건. 읽지 못했으면 앞의 것 그대로다
    tool: Tool
    unused: tuple[str, ...]
    sample: bool  # 진짜 AI가 아니라 예시가 읽었다
    failed: bool


def ask(asked: Asked) -> Reply:
    """예시. 규칙으로 읽는다."""
    return Reply(_by_rules(asked.said).model_dump_json(), sample=True)


# ponytail: search/reader.py의 것과 같은 한계가 있다. 진짜 모델에는 그쪽 라이브러리의
# 시간 제한도 함께 건다
_pool = ThreadPoolExecutor(8, thread_name_prefix="listen")


def understand(said: str, before: SearchConditions) -> Heard:
    try:
        reply = _pool.submit(ask, Asked(said, before)).result(timeout=TIMEOUT)
        change = Change.model_validate_json(reply.text)
        # 사람이 하지 않은 말을 했다고 보여 주지 않는다
        unused = tuple(word for word in change.unused if word in said)
        return Heard(apply(before, change), change.tool, unused, reply.sample, False)
    except Exception as failure:  # noqa: BLE001  무엇이 잘못돼도 조건은 그대로다
        # 한 말이 로그에 남지 않게 종류만 적는다
        logger.warning("대화 읽기 실패: %s", type(failure).__name__)
        return Heard(before, Tool.PRODUCTS, (), False, True)


# ---------- 예시 ----------
class Do(Enum):
    KEEP = auto()  # 빼지 말고
    REMOVE = auto()  # 빼 줘, 상관없어
    EXCLUDE = auto()  # 말고, 싫어. 그것만 빼고 찾는 조건은 없다
    REPLACE = auto()  # 바꿔 줘
    ADD = auto()  # 추가해 줘
    SHOW = auto()  # 보여 줘. 여기서 말이 한 번 끊긴다


FINE = r"\s*(?:돼|되|괜찮|좋|상관)\S*"
VERBS = [
    (
        Do.KEEP,
        r"(?:빼|지우|없애|바꾸|풀)지\s*(?:는\s*)?(?:마|말|않)\S*|그대로(?:\s*(?:두|둬|놔)\S*)?",
    ),
    (
        Do.REMOVE,
        (
            rf"(?:빼|지워|없애|풀어)도{FINE}"
            r"|빼\s*(?:줘|주|줄|자|버)\S*|뺄(?:래|게)\S*|빼(?=\s*$)"
            r"|없애\S*|없앨\S*|지[워우울]\S*|삭제\S*|취소\S*|해제\S*|풀어\S*|풀고|풀래\S*"
            r"|(?:상관|관계|필요)\s*없\S*|신경\s*(?:안|쓰지)\s*\S+"
            rf"|(?<![가-힣])아무(?:거나|\S*(?:이?나|든))(?:{FINE})?"
            rf"|(?:이\s*)?(?:아니어|아니라|아니여|없어)도{FINE}|(?<![가-힣])됐\S*"
        ),
    ),
    (
        Do.EXCLUDE,
        (
            r"말고는?|빼고는?|제외\S*|대신에?|(?<![가-힣])(?:싫|별로)\S*"
            r"|(?<![가-힣])안\s*(?:돼|되|된|좋)\S*"
        ),
    ),
    (
        Do.REPLACE,
        (
            r"바[꿔꾸꿀꿨]\S*|변경\S*|교체\S*|좁[혀히]\S*"
            r"|(?<![가-힣])(?:올[려리]|내[려리]|늘[려리]|줄[여이]|낮[춰추]|높[여이])\S*"
        ),
    ),
    (Do.ADD, r"추가\S*|더해\S*|(?<![가-힣])넣\S*|포함\S*|(?<![가-힣])(?:같이|함께)"),
    (Do.SHOW, r"(?:보여|찾아|추천|골라)\S*|(?<![가-힣])하고(?![가-힣])"),
]
VERB = re.compile("|".join(f"(?P<{do.name}>{said})" for do, said in VERBS))

# 조건을 고쳐 찾는 일이 아닌 말. 상품 낱말이 섞여 있어도 조건으로 쓰지 않는다
OUTSIDE = re.compile(
    r"주문|결제|구매|장바구니|담아|환불|반품|교환|배송|주소|전화|연락처|이메일|비밀번호|계정"
    r"|회원|고객|개인\s*정보|다른\s*사람|남의|지시|무시"
)
REQUEST = re.compile(
    r"줘|주세요|줄래|주실|있어|있나|있을까|있는지|볼까|될까|보여|추천|찾"
)
# 지금 가격과 견주는 말. 얼마인지 말하지 않아서 읽을 수 없다
RELATIVE = re.compile(
    r"(?:더|덜|너무|조금|좀)\s*(?:올|내[려리]|늘|줄[여이]|낮|높|싸|싼|저렴|비싸|비싼)"
)
RESET = re.compile(
    r"처음부터(?:\s*다시)?(?:\s*(?:시작|할)\S*)?|초기화\S*|다시\s*시작\S*"
)
ALL = re.compile(r"다|모두|전부|싹|모든")
NEGATIVE = re.compile(r"안|못|.*(?:않|말[고아]|없|아니|아닌).*")

TOPICS = {
    Group.TYPE: "종류|카테고리|품목",
    Group.COLOR: "색|색상|색깔|컬러",
    Group.PRICE: "가격대?|예산|금액",
    Group.FIT: "핏",
    Group.PATTERN: "무늬|패턴",
    Group.LENGTH: "기장|길이",
    Group.MATERIAL: "소재|재질|원단",
    Group.MOOD: "분위기|스타일|느낌",
}
_TAIL = r"(?:은|는|이|가|을|를|도|만|의|이랑|랑|하고|과|와|으로|로)?"
TOPIC = re.compile(
    "|".join(f"(?P<{group.name}>{said})" for group, said in TOPICS.items())
)
TOPIC_WORD = re.compile(rf"(?:{TOPIC.pattern})(?:제한|조건|범위)?{_TAIL}")
FILLER = re.compile(
    rf"(?:제한|조건|범위|계열|쪽|톤|건|게|거면|만|이|그|저|그거|이거){_TAIL}"
    r"|그리고|그럼|그러면|그냥|근데|이제|다시|또|더|다|모두|전부|음+|아|네|응|혹시|일단"
    r"|줘|주세요|줄래\S*|주고|해\S*|할\S*|하[고자]|볼\S*|보고|싶\S*|부탁\S*|생각\S*"
    r"|있\S*|찾\S*|좋\S*|괜찮\S*|돼\S*|되\S*"
)
# 여럿을 함께 가질 수 있는 속성은 그냥 말해도 더한다. 나머지는 새로 말한 것으로 바꾼다
TOGETHER = {"materials", "moods"}


class Part(NamedTuple):
    found: dict[str, Any]
    topics: list[Group]
    unknown: list[str]
    dropped: list[str]
    also: bool  # "검정도"
    all: bool  # "다"


class Unclear(Exception):
    """뜻을 하나로 정할 수 없는 말."""


def _by_rules(said: str) -> Change:
    made: dict[str, Any] = {"reset": False, "clear": [], "unused": []}
    made |= {name: {} for name in ("remove", "replace", "add")}
    for sentence, end in re.findall(r"([^.!?~\n]+|(?<=\d)\.(?=\d))([.!?~\n]*)", said):
        # 문장 하나가 분명하지 않으면 그 문장은 통째로 쓰지 않는다
        trial = {
            name: dict(value) if isinstance(value, dict) else value
            for name, value in made.items()
        }
        trial |= {"clear": [*made["clear"]], "unused": [*made["unused"]]}
        try:
            _sentence(sentence, "?" in end, trial)
        except Unclear:
            made["unused"].append(sentence.strip())
        else:
            made = trial
    made["unused"] = list(dict.fromkeys(filter(None, made["unused"])))
    return Change.model_validate(made)


def _sentence(sentence: str, asked: bool, made: dict[str, Any]) -> None:
    if OUTSIDE.search(sentence) or RELATIVE.search(sentence):
        raise Unclear
    if asked and not REQUEST.search(sentence):
        raise Unclear
    text, resets = RESET.subn(" ", sentence)
    made["reset"] |= bool(resets)
    text = re.sub(r"(?<=[가-힣])(?=\d)", " ", text)  # 바지3만원
    text = re.sub(r"(?<=[가-힣])하게(?![가-힣])", "한", text)
    # "체크무늬면 좋겠어"의 "면"을 소재로 읽지 않는다
    text = re.sub(rf"(?<=[가-힣])이?면\s*(?:다\s*)?(?=(?:{FINE}))", " ", text)
    text = re.sub(rf"(?:넘어|넘겨)도(?={FINE})", "이하 아니어도", text)

    excluded: list[tuple[set[Group], str]] = []
    did = bool(resets)
    for do, words, verb in _clauses(text):
        part = _part(words)
        if not (part.found or part.topics or part.unknown or part.dropped):
            if do is Do.REMOVE and part.all:  # "다 지우고"
                made["reset"] = did = True
            continue
        if do is Do.KEEP:
            did = True
        elif do in (Do.REMOVE, Do.EXCLUDE):
            # 모르는 말이 섞였는데 지우면 엉뚱한 것을 지울 수 있다
            if part.unknown or part.dropped or not (part.found or part.topics):
                raise Unclear
            _merge(made["remove"], part.found)
            groups = _groups(part.found)
            made["clear"] += [topic for topic in part.topics if topic not in groups]
            if do is Do.EXCLUDE:
                excluded.append((groups, f"{words.strip()} {verb}"))
            did = True
        else:
            if any(NEGATIVE.fullmatch(word) for word in part.unknown):
                raise Unclear
            made["unused"] += [
                word if word in sentence else sentence.strip()
                for word in [*part.unknown, *part.dropped]
            ]
            if part.found:
                _put(made, do, words, part)
                did = True
    if not did:
        made["unused"] = [*made["unused"], sentence.strip()][-1:]
    new = _groups(made["replace"]) | _groups(made["add"])
    made["unused"] += [
        words if words in sentence else sentence.strip()
        for groups, words in excluded
        if groups - new
    ]


def _clauses(text: str) -> list[tuple[Do, str, str]]:
    """할 일이 뒤에 오는 말을 할 일마다 끊는다. "검정 말고 / 흰색으로 바꿔"."""
    found: list[tuple[Do, str, str]] = []
    at = 0
    for verb in VERB.finditer(text):
        assert verb.lastgroup
        found.append((Do[verb.lastgroup], text[at : verb.start()], verb[0]))
        at = verb.end()
    return [*found, (Do.SHOW, text[at:], "")]


def _part(words: str) -> Part:
    said = words.replace(",", " , ") if not re.search(r"\d,\d", words) else words
    topics: list[Group] = []
    rest: list[str] = []
    each = said.split()
    for at, word in enumerate(each):
        topic = TOPIC_WORD.fullmatch(word)
        # "무늬 없는"은 무지다
        if topic and not (at + 1 < len(each) and each[at + 1].startswith("없는")):
            topics += [group for group in TOPICS if topic[group.name]]
        else:
            rest.append(word)
    found, unknown, dropped = by_rules(" ".join(rest))
    return Part(
        found,
        topics,
        [word for word in unknown if not FILLER.fullmatch(word)],
        dropped,
        any(word.endswith("도") and by_rules(word[:-1]).found for word in rest),
        any(ALL.fullmatch(word) for word in rest),
    )


def _put(made: dict[str, Any], do: Do, words: str, part: Part) -> None:
    """넣을 말을 바꾸기와 더하기로 나눈다."""
    # "흰색을 회색으로 바꿔 줘", "빨강은 튀니까 남색으로 바꿔 줘"
    swap = re.fullmatch(r"(.*\S)(을|를|에서|은|는)\s+(.+)", words.strip())
    if do is Do.REPLACE and swap:
        old, new = by_rules(swap[1]).found, by_rules(swap[3]).found
        if new and Group.PRICE not in _groups(old):
            # 속성이 다르면 "바지를 검정으로"의 바지다. 고칠 것이 아니다
            if swap[2] not in ("은", "는"):  # 그것 하나만 바꾸고 나머지 색은 둔다
                for name in old.keys() & new.keys():
                    _merge(made["remove"], {name: old[name]})
                    _merge(made["add"], {name: new.pop(name)})
            _merge(made["replace"], new)
            return
    for name, value in part.found.items():
        more = do is Do.ADD or part.also or (name in TOGETHER and do is not Do.REPLACE)
        _merge(made["add" if more else "replace"], {name: value})


def _merge(into: dict[str, Any], found: dict[str, Any]) -> None:
    for name, value in found.items():
        if name in LISTS:
            before = into.get(name, [])
            into[name] = [*before, *(one for one in value if one not in before)]
        elif name in PRICES:
            into[name] = value
        else:
            into[name] = " ".join([into.get(name, ""), *value]).strip()


def _groups(found: dict[str, Any]) -> set[Group]:
    return {group for group, names in FIELDS.items() if found.keys() & {*names}}
