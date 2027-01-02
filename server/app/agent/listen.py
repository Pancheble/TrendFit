"""대화에서 한 말을 조건의 변화로 읽는 곳.

`AGENT_MODEL`에 Bedrock의 모델 이름이 있으면 그 LLM에 묻고(prompt.py), 없거나 부를 권한이
없으면 정해 둔 낱말만 읽는 예시가 읽는다. 예시는 낱말과 가격을 말로 찾기의 규칙
(search/reader.py)으로 읽고, 여기서는 그것을 더할지, 바꿀지, 지울지만 가린다.

해석기가 받는 것은 `Asked`뿐이다. DB 연결, 회원, 주문, 상품의 이름과 설명은 넘기지 않는다.
돌려주는 것은 `Change`뿐이고, 형식에 맞지 않거나 늦으면 버리고 조건을 그대로 둔다.
답하기(talk.py)를 켰으면 손님에게 할 말을 다른 LLM 호출로 동시에 받는다. 취향 요약은 그
호출에만 넘긴다.
"""

import json
import logging
import os
import re
import time
from concurrent.futures import Future, ThreadPoolExecutor
from enum import Enum, auto
from typing import Any, NamedTuple

from app import llm
from app.agent import talk
from app.agent.change import (
    FIELDS,
    LISTS,
    PRICES,
    SAME,
    Change,
    Group,
    OutfitChange,
    Thing,
    Tool,
    apply,
)
from app.agent.prompt import INSTRUCTIONS
from app.contract import BEAUTY, Category, Shelf
from app.cosmetics.conditions import Change as CosmeticChange
from app.cosmetics.conditions import Op
from app.cosmetics.listen import understand as cosmetic
from app.outfit.compose import PARTS
from app.outfit.listen import KINDS
from app.search.reader import Reply, SearchConditions, by_rules, totals

logger = logging.getLogger(__name__)

TIMEOUT = 5.0  # 초. 잰 303번 중 가장 긴 답이 1.72초였다(docs/validation/chat.md)
MAX_TOKENS = 500  # 답은 길어야 200토큰쯤이다


class Asked(NamedTuple):
    """해석기가 볼 수 있는 전부. 말 속의 이메일과 전화번호는 가린 뒤다."""

    said: str
    conditions: SearchConditions  # 지금까지의 조건
    tool: Tool  # 지금 하던 일
    budget: int | None  # 코디의 예산. 무엇을 고정했는지는 넘기지 않는다


class Heard(NamedTuple):
    conditions: SearchConditions  # 고친 조건. 읽지 못했으면 앞의 것 그대로다
    tool: Tool
    outfit: OutfitChange  # 어느 상품인지는 아직 찾지 않았다
    unused: tuple[str, ...]
    sample: bool  # 진짜 AI가 아니라 예시가 읽었다
    failed: bool
    cosmetics: tuple[CosmeticChange, ...] = ()
    detail: Thing | None = None  # 어느 상품인지는 아직 찾지 않았다
    reply: str | None = None  # LLM이 한 말. null이면 정해 둔 글만 보인다


def model() -> str | None:
    """쓸 LLM. null이면 예시가 읽는다."""
    return os.environ.get("AGENT_MODEL") or None


def ask(asked: Asked) -> Reply:
    if name := model():
        try:
            return Reply(_by_llm(name, asked).text, sample=False)
        except llm.Unavailable as failure:
            logger.warning("LLM을 부를 수 없어 예시로 읽음: %s", failure)
    return Reply(_by_rules(asked.said, asked.tool).model_dump_json(), sample=True)


# ponytail: 답이 늦으면 버리지만 부른 일은 끝날 때까지 자리를 차지한다. llm.py의 시간
# 제한이 같아서 오래 쌓이지는 않는다. 한꺼번에 8명 넘게 말하면 뒤의 말은 기다린다
_pool = ThreadPoolExecutor(8, thread_name_prefix="listen")
# 답이 늦어도 조건 읽기가 자리를 기다리지 않게 나눈다
_talkers = ThreadPoolExecutor(8, thread_name_prefix="talk")


def understand(
    said: str,
    before: SearchConditions,
    tool: Tool = Tool.PRODUCTS,
    budget: int | None = None,
    mine: talk.Known | None = None,
) -> Heard:
    """mine을 주면 답도 받는다. 답이 잘못돼도 읽은 조건은 그대로 쓴다."""
    until = time.monotonic() + TIMEOUT
    try:
        hidden, found = hide(said)
        conditions = before.model_copy(update={"text": hide(before.text)[0]})
        asked = Asked(hidden, conditions, tool, budget)
        name = model()
        words = (
            _talkers.submit(talk.ask, name, hidden, mine, TIMEOUT)
            if mine and name
            else None
        )
        reply = _pool.submit(ask, asked).result(timeout=TIMEOUT)
        change = Change.model_validate_json(reply.text)
        after = apply(before, change)
        # 사람이 하지 않은 말을 했다고 보여 주지 않는다
        unused = [word for word in change.unused if word in hidden]
        return Heard(
            after,
            change.tool,
            change.outfit.model_copy(
                update={"pin": tuple(_said(one, hidden) for one in change.outfit.pin)}
            ),
            tuple(show(word, found) for word in unused),
            reply.sample,
            False,
            change.cosmetics,
            change.detail and _said(change.detail, hidden),
            # 상세와 화장품은 등록된 정보만 말해야 해서 LLM의 말을 쓰지 않는다
            _checked(
                words,
                until,
                hidden,
                [before, after],
                mine,
                idle=change.tool is Tool.PRODUCTS and after == SearchConditions(),
            )
            if words and mine and change.tool in (Tool.PRODUCTS, Tool.OUTFIT)
            else None,
        )
    except Exception as failure:  # noqa: BLE001  무엇이 잘못돼도 조건은 그대로다
        # 한 말이 로그에 남지 않게 종류만 적는다
        logger.warning("대화 읽기 실패: %s", type(failure).__name__)
        return Heard(before, tool, SAME, (), False, True)


def _checked(
    words: Future[str],
    until: float,
    said: str,
    conditions: list[SearchConditions],
    mine: talk.Known,
    *,
    idle: bool,
) -> str | None:
    """제때 온, 보여도 되는 말만 돌려준다."""
    try:
        reply = words.result(timeout=max(0.0, until - time.monotonic()))
        why = talk.trouble(reply, said, conditions, mine, idle=idle)
    except Exception as failure:  # noqa: BLE001  답이 없어도 찾기는 된다
        reply, why = "", type(failure).__name__
    if why:
        # 한 말과 답이 로그에 남지 않게 까닭만 적는다
        logger.warning("대화의 답을 버림: %s", why)
        return None
    return " ".join(reply.split())


def _said(thing: Thing, said: str) -> Thing:
    """말하지 않은 색은 뺀다. LLM이 앞의 조건에 있는 색을 옮겨 적을 때가 있다.

    색이 적히지 않은 상품도 많아서, 그대로 두면 화면의 상품을 못 찾는다.
    """
    if thing.color is None or thing.color in by_rules(said).found.get("colors", ()):
        return thing
    return thing.model_copy(update={"color": None})


# ---------- 가리기 ----------
PRIVATE = re.compile(
    r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
    # 010-1234-5678, 01012345678, +82 10 1234 5678, 02-123-4567
    r"|(?<!\d)(?:\+82[-.\s]?\d{1,2}|0\d{1,2})[-.\s]?\d{3,4}[-.\s]?\d{4}(?!\d)",
    re.ASCII,
)


def hide(said: str) -> tuple[str, list[str]]:
    """이메일과 전화번호를 가린 말과, 가린 것."""
    found: list[str] = []

    def take(match: re.Match[str]) -> str:
        found.append(match[0])
        return f"[가림{len(found)}]"

    return PRIVATE.sub(take, said), found


def show(word: str, found: list[str]) -> str:
    """가린 것을 말한 사람에게 보일 때는 되돌린다."""
    for number, one in enumerate(found, 1):
        word = word.replace(f"[가림{number}]", one)
    return word


# ---------- LLM ----------
def _by_llm(name: str, asked: Asked) -> llm.Answer:
    data = {
        "said": asked.said,
        "conditions": asked.conditions.model_dump(
            mode="json", exclude_defaults=True, exclude_none=True
        ),
        "tool": asked.tool,
        "budget": asked.budget,
    }
    answer = llm.ask(
        name,
        INSTRUCTIONS,
        json.dumps(data, ensure_ascii=False),
        max_tokens=MAX_TOKENS,
        timeout=TIMEOUT,
    )
    return answer._replace(text=_json(answer.text))


# 지울 조건을 속성의 이름으로 적을 때가 있다. 뜻이 하나라서 고쳐 읽는다. 가격은 한쪽만
# 지우라는 말일 수 있어 고치지 않는다
CLEAR = {
    name: group
    for group, names in FIELDS.items()
    for name in names
    if group is not Group.PRICE
} | {"category": Group.TYPE, "kind": Group.TYPE}


def _json(text: str) -> str:
    """답에서 JSON만 꺼내고 비워 둔 값(null)을 뺀다. 나머지는 `Change`가 검사한다."""
    found = json.loads(text[text.index("{") : text.rindex("}") + 1])
    if isinstance(cleared := found.get("clear"), list):
        found["clear"] = [CLEAR.get(str(name), name) for name in cleared]
    return json.dumps({k: _filled(v) for k, v in found.items() if v is not None})


def _filled(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _filled(v) for k, v in value.items() if v is not None}
    return [_filled(one) for one in value] if isinstance(value, list) else value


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
# 취향은 빼고 찾으라는 말. 조건이 아니라서 지우고 읽는다. 여기의 "무시"는 OUTSIDE가
# 아니다. "취향은 무시해"처럼 뒤에 찾는 말이 없는 것은 지우지 않는다
NO_TASTE = re.compile(
    r"(?:(?<![가-힣])(?:내|나의|제)\s*)?(?:평소\s*)?(?:취향|(?<=평소 )스타일)"
    r"(?:\s*(?:기록|데이터|정보))?(?:은|는|을|를|이|가|도)?\s*"
    r"(?:무시하고(?:서)?|상관\s*(?:없이|말고)|신경\s*(?:쓰지\s*말고|안\s*쓰고)|말고|빼고)"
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


SENTENCE = re.compile(r"([^.!?~\n]+|(?<=\d)\.(?=\d))([.!?~\n]*)")


def _by_rules(said: str, tool: Tool) -> Change:
    said = NO_TASTE.sub("", said).strip()
    if found := _detail(said) or _cosmetics(said, tool):
        return found
    if tool in (Tool.COSMETICS, Tool.DETAIL):
        tool = Tool.PRODUCTS
    if _calls_outfit(said, tool):
        return _outfit(said, tool)
    made: dict[str, Any] = {"reset": False, "clear": [], "unused": []}
    made |= {name: {} for name in ("remove", "replace", "add")}
    for sentence, end in SENTENCE.findall(said):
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
        # "재킷 아무거나"는 재킷을 빼라는 말이 아니다. "색은 아무거나"만 지운다
        if do is Do.REMOVE and verb.startswith("아무거나") and not part.topics:
            do = Do.SHOW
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


# ---------- 코디 ----------
_THIS = r"(?<![가-힣])(?:이|그|저|요)"
THIS = re.compile(rf"{_THIS}\s+(?=[가-힣])")
# 종류를 말하지 않고 가리키는 말. "이거", "이 상품"
IT = re.compile(rf"{_THIS}\s*(?:거|것|걸|건|상품|제품|옷|아이템)(?![가-힣]*지)[가-힣]*")
CALL = re.compile(r"코디|한\s*벌|(?<![가-힣])룩|고정")
FOR = re.compile(
    r"(?:코디|한\s*벌|룩)(?:하기|할|용|에|이랑|랑)"
)  # "코디하기 좋은 셔츠"
MATCHED = re.compile(r"어울|맞[는춰추]|입[을기어지]|신[을기어]|매치")
# 말뜻은 같은데 모양이 다른 말
SAME_AS = [
    (re.compile(r"^\s*(?:아니다|아니|아냐|에이)[\s,]+"), ""),
    # "25만 원은 안 넘게", "20만 원은 넘는 걸로"
    (re.compile(r"(?<=[만천원])\s*(?:은|는|이|가|을|를)\s+(?=안\s*넘|넘)"), " "),
    (re.compile(r"고정(?:은|을)?\s*안\s*해도\s*(?:돼|되|괜찮)\S*"), "고정 풀어"),
    (re.compile(r"없던\s*(?:걸|것)\S*"), "없애"),
]
WONDERING = re.compile(r"까\s*말까|고민")
# 상품을 찾는 말이거나 코디로 할 수 없는 말
ELSE = re.compile(r"비슷|닮")
FINISH = re.compile(r"(?<![가-힣])(?:상품|제품|옷)[가-힣]*")
PINNING = re.compile(r"고정\S*(?:\s*(?:해|시켜)\S*)?")
NOT_PINNING = re.compile(r"고정\S*지\s*(?:마|말|않)|고정(?:은|을)?\s*(?:하지|안|못)")
RELEASING = re.compile(r"풀|해제|취소")
OUTFIT_FILLER = re.compile(
    r"코디\S*|룩\S*|한|벌\S*|한벌\S*|어울\S*|맞[는춰추]\S*|입[을기고]\S*|매치\S*"
    r"|신[을기어]\S*|뭐\S*|아예|나머지\S*|총|총액\S*|합쳐\S*|합계\S*|전체\S*|만들\S*|짜\S*|부탁\S*|가능\S*|어때\S*"
)


def _types(text: str) -> list[Thing]:
    return _types_of(by_rules(text).found)


def _types_of(found: dict[str, Any]) -> list[Thing]:
    """말한 종류와 부위."""
    return [
        *(Thing(kind=kind) for kind in found.get("kinds", ())),
        # 코디의 부위 가운데 뷰티는 립뿐이다
        *(
            Thing(part=Category.LIP if part == Shelf.BEAUTY else part)
            for part in found.get("categories", ())
        ),
    ]


def _calls_outfit(said: str, now: Tool) -> bool:
    """코디를 부르는 말인지. 가격만 말하면 지금 하던 일의 가격이다."""
    if OUTSIDE.search(said):
        return now is Tool.OUTFIT
    if ELSE.search(said):
        return now is Tool.OUTFIT and not _types(said)
    if wanted := FOR.search(said):
        return not _types(said[wanted.end() :])
    if CALL.search(said):
        return True
    pointed = THIS.search(said) or IT.search(said)
    if now is Tool.PRODUCTS:
        # "이 바지에 어울리는 거". "이 바지에 어울리는 신발"은 신발을 찾는 말이다
        matched = MATCHED.search(said)
        return bool(pointed and matched and not _types(said[matched.end() :]))
    if pointed or WONDERING.search(said):
        return True
    if any(NEGATIVE.fullmatch(word) for word in by_rules(said).unknown):
        return True  # 찾는 말인지 분명하지 않으면 하던 일에 머문다
    verbs = {Do[verb.lastgroup] for verb in VERB.finditer(said) if verb.lastgroup}
    if verbs - {Do.SHOW, Do.ADD}:
        return True  # "신발은 그대로", "바지를 치마로 바꿔 줘"
    return not (_types(said) or FINISH.search(said))


def _outfit(said: str, now: Tool) -> Change:
    made: dict[str, Any] = {"pin": [], "release": []}
    unused: list[str] = []
    did = False
    for sentence, end in SENTENCE.findall(said):
        # 상품을 찾을 때처럼, 분명하지 않은 문장은 통째로 쓰지 않는다
        trial = {**made, "pin": [*made["pin"]], "release": [*made["release"]]}
        try:
            missed = _outfit_sentence(sentence, "?" in end, trial)
        except Unclear:
            unused.append(sentence.strip())
        else:
            made, did = trial, True
            unused += missed
    return Change(
        # 하나도 알아듣지 못했으면 하던 일을 바꾸지 않는다
        tool=Tool.OUTFIT if did else now,
        outfit=OutfitChange.model_validate(made),
        unused=tuple(dict.fromkeys(filter(None, unused))),
    )


def _outfit_sentence(sentence: str, asked: bool, made: dict[str, Any]) -> list[str]:
    """한 문장을 읽어 made에 넣고, 쓰지 못한 말을 돌려준다."""
    text = sentence
    for pattern, plain in SAME_AS:
        text = pattern.sub(plain, text)
    never = (OUTSIDE, RELATIVE, ELSE, NOT_PINNING, WONDERING)
    if any(no.search(text) for no in never):
        raise Unclear
    if asked and not any(ok.search(text) for ok in (REQUEST, CALL, MATCHED)):
        raise Unclear
    text, resets = RESET.subn(" ", text)
    if resets:
        made |= {"reset": True, "pin": [], "release": []}
    text = re.sub(r"(?<=[가-힣])(?=\d)", " ", text)
    text = re.sub(r"(?<=[가-힣])이?면\s*(?:다\s*)?(?=(?:돼|되|괜찮|좋))", " ", text)
    did = bool(resets) or bool(CALL.search(text))
    changed = bool(resets)
    unused: list[str] = []
    for do, words, verb in _clauses(text):
        words, prices = totals(words)
        if any(
            _types(re.sub(r"^(?:인|의|짜리)?\s*", "", p.after).split(" ")[0])
            for p in prices
        ):
            raise Unclear  # "3만 원 이하 바지로 코디"의 3만 원은 한 벌의 예산이 아니다
        its = len(IT.findall(words))
        this = bool(its or THIS.search(words))
        words = IT.sub(" ", words)
        pinning = bool(PINNING.search(words))
        words = PINNING.sub(" ", words)
        part = _part(words)
        # "이 슬랙스 괜찮네요, 이걸로"의 "이걸로"는 슬랙스다
        things = _things(words) or [Thing()] * bool(its)
        if any(NEGATIVE.fullmatch(word) for word in part.unknown) and not (
            # 할 일을 말한 뒤에 붙인 이유. "신발은 풀어 줘 안 어울려"
            changed and do is Do.SHOW and not (things or prices)
        ):
            raise Unclear
        if do is Do.REMOVE:
            # 모르는 말이 섞였는데 풀면 엉뚱한 것을 풀 수 있다
            strange = [w for w in part.unknown if not OUTFIT_FILLER.fullmatch(w)]
            if strange or part.dropped:
                raise Unclear
            if Group.PRICE in part.topics or prices:
                made |= {"budget": None, "unlimited": True}
            elif pinning or RELEASING.search(verb):
                if its or not (things or pinning):
                    raise Unclear
                made["release"] += [_part_of(thing) for thing in things] or PARTS
            else:
                raise Unclear  # "신발은 빼 줘". 부위를 비우는 조건은 없다
            did = changed = True
            continue
        if do is Do.EXCLUDE or (do is Do.REPLACE and things and not this):
            raise Unclear  # "치마 말고", "바지를 검은색으로 바꿔 줘"
        if prices:
            made |= {"budget": prices[-1].amount, "unlimited": False}
        made["pin"] += things
        changed |= bool(prices or things)
        did |= changed or do is Do.KEEP
        unused += [
            word if word in sentence else sentence.strip()
            for word in words.split()
            if not _used(word, bool(things))
        ]
    if not did:
        raise Unclear
    return unused


def _things(words: str) -> list[Thing]:
    """가리킨 것. "검은 패딩이랑 청바지"처럼 이은 것은 나눠서 색이 섞이지 않게 한다."""
    found: list[Thing] = []
    for piece in re.split(r"(?<=[가-힣])(?:이?랑|하고|와|과)\s+|,", words):
        said = by_rules(piece).found
        things, colors = _types_of(said), said.get("colors", [])
        if things and colors:
            if len(things) > 1 or len(colors) > 1:
                raise Unclear
            things = [things[0].model_copy(update={"color": colors[0]})]
        found += things
    return found


def _part_of(thing: Thing) -> Category:
    part = KINDS[thing.kind].part if thing.kind else thing.part
    assert part
    return part


def _used(word: str, things: bool) -> bool:
    """조건으로 썼거나, 알릴 만한 뜻이 없는 말인지."""
    if any(one.fullmatch(word) for one in (FILLER, OUTFIT_FILLER, TOPIC_WORD)):
        return True
    found, unknown, dropped = by_rules(word)
    usable = {"kinds", "categories", *(["colors"] if things else [])}
    return not (unknown or dropped or found.keys() - usable)


# ---------- 상세와 화장품 ----------
DETAIL = re.compile(r"자세히|자세한|상세|사이즈|치수|재고|설명")


def _detail(said: str) -> Change | None:
    """ "이 바지 자세히 보여 줘". 가리킨 상품이 하나일 때만 읽는다."""
    if not DETAIL.search(said) or OUTSIDE.search(said) or CALL.search(said):
        return None
    if not (THIS.search(said) or IT.search(said)):
        return None
    try:
        things = _things(DETAIL.sub(" ", IT.sub(" ", said))) or [Thing()]
    except Unclear:
        return None
    return Change(tool=Tool.DETAIL, detail=things[0]) if len(things) == 1 else None


COSMETIC = {*BEAUTY, Shelf.BEAUTY}


def _cosmetics(said: str, now: Tool) -> Change | None:
    """성분이나 피부 타입을 말했을 때. 말을 읽는 일은 성분으로 찾기의 예시가 한다."""
    here = now is Tool.COSMETICS
    stay = Change(tool=now, unused=(said.strip(),)) if here else None
    if OUTSIDE.search(said):
        return stay
    found = by_rules(said).found
    clothes = {*found.get("categories", ())} - COSMETIC
    if CALL.search(said) or clothes or found.keys() & {"kinds", "colors"}:
        return None
    heard = cosmetic(said)
    small = {Op.CATEGORY, Op.RESET}  # 상품을 찾을 때도 하는 말
    if not here and (
        found.keys() & {*PRICES} or {c.op for c in heard.changes} <= small
    ):
        return None
    return (
        Change(
            tool=Tool.COSMETICS,
            cosmetics=tuple(heard.changes),
            unused=tuple(word for word in heard.unknown if word in said),
        )
        if heard.changes
        else stay
    )
