"""찾는 말을 조건으로 읽는 곳. 진짜 모델은 `ask`와 `embed`만 바꿔 끼운다(#127).

지금은 외부 API를 부르지 않는 예시다. 공통 속성을 부르는 낱말과 가격 표현만 규칙으로
읽고, 모르는 말은 `text`에 남겨 단어 검색에 넘긴다. 뜻을 거꾸로 읽지 않도록 "검정 말고"처럼
빼라는 말은 조건으로 만들지 않고 못 쓴 말로 돌려준다.

어느 쪽이든 답은 JSON이고 `Reading`으로 검증한다. 공통 속성에 없는 값이 하나라도 있으면
답을 통째로 버리고 말 그대로 단어 검색을 한다.
"""

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from typing import Annotated, Any, NamedTuple, Self

from pydantic import Field, field_validator, model_validator

from app.catalog.virtual import COLOR_WORDS
from app.contract import (
    Category,
    ColorName,
    ContractModel,
    Embedding,
    Fit,
    Length,
    Material,
    Mood,
    Pattern,
    Shelf,
    ShelfIn,
)
from app.outfit.listen import COLORS, KINDS, PARTS_SAID, Kind

logger = logging.getLogger(__name__)

TIMEOUT = 3.0  # 초. 재지 않고 정한 시작값이다
LONGEST = 200  # 한 번에 찾는 말의 글자 수

# 뜻 검색에 쓸 임베딩 모델 이름. 저장된 `sample-*`는 자리를 채우는 값이라 쓰지 않는다.
# 진짜 임베딩이 생기면(#127) product_embeddings.model의 이름을 적는다
EMBEDDING: str | None = None

Price = Annotated[int, Field(ge=0, le=1_000_000_000)]


class SearchConditions(ContractModel):
    """찾는 조건. 종류, 색, 가격은 꼭 지키고 나머지는 순서에만 쓴다.

    한 속성에 값이 여럿이면 그중 하나면 된다.
    """

    categories: tuple[ShelfIn, ...] = ()
    # 공통 속성에 없는 더 좁은 종류(재킷, 치마). 상품 이름으로 가른다
    kinds: tuple[Kind, ...] = ()
    colors: tuple[ColorName, ...] = ()
    min_price: Price | None = None
    max_price: Price | None = None
    fits: tuple[Fit, ...] = ()
    patterns: tuple[Pattern, ...] = ()
    lengths: tuple[Length, ...] = ()
    materials: tuple[Material, ...] = ()
    moods: tuple[Mood, ...] = ()
    text: Annotated[str, Field(max_length=LONGEST)] = ""  # 단어로 찾을 말

    @field_validator("categories")
    @classmethod
    def once(cls, shelves: tuple[Shelf, ...]) -> tuple[Shelf, ...]:
        """예전 값 둘이 같은 뷰티가 될 수 있다."""
        return tuple(dict.fromkeys(shelves))

    @model_validator(mode="after")
    def price_range(self) -> Self:
        if None not in (self.min_price, self.max_price):
            assert self.min_price is not None and self.max_price is not None
            if self.min_price > self.max_price:
                raise ValueError("가격 범위가 거꾸로예요")
        return self


class Reading(ContractModel):
    conditions: SearchConditions
    ignored: tuple[str, ...] = ()  # 알아봤지만 조건으로 쓰지 못한 말


class Reply(NamedTuple):
    text: str
    sample: bool


class Read(NamedTuple):
    reading: Reading
    sample: bool  # 진짜 AI가 아니라 예시가 읽었다
    failed: bool  # 읽지 못해서 말 그대로 단어로만 찾는다


class Rules(NamedTuple):
    found: dict[str, Any]  # SearchConditions의 값. text에는 아는 말만 있다
    unknown: list[str]
    dropped: list[str]  # "검정 말고", 읽지 못한 가격


def by_rules(said: str) -> Rules:
    """규칙으로 읽는다. 대화로 찾기(#66)의 예시도 함께 쓴다."""
    rest, prices = _prices(said)
    found, unknown, dropped = _words(rest)
    return Rules({**found, **prices}, unknown, dropped)


def ask(said: str) -> Reply:
    """예시. 규칙으로 읽는다."""
    found, unknown, dropped = by_rules(said)
    text = " ".join([*unknown, *found.pop("text", [])])
    return Reply(
        json.dumps({"conditions": {**found, "text": text}, "ignored": dropped}),
        sample=True,
    )


def embed(conditions: SearchConditions) -> Embedding | None:
    """찾는 말의 임베딩. null이면 뜻 검색을 하지 않는다."""
    return None


# ponytail: 끝내 답하지 않는 모델이 자리를 다 차지하면 그동안은 모두 단어 검색이 된다.
# 진짜 모델에는 그쪽 라이브러리의 시간 제한도 함께 건다
_pool = ThreadPoolExecutor(8, thread_name_prefix="reader")


def read(said: str) -> Read:
    """늦거나 틀린 답이면 예외 없이 단어 검색으로 돌린다."""
    try:
        reply = _pool.submit(ask, said).result(timeout=TIMEOUT)
        return Read(Reading.model_validate_json(reply.text), reply.sample, False)
    except Exception as failure:  # noqa: BLE001  무엇이 잘못돼도 검색은 된다
        # 찾은 말이 로그에 남지 않게 종류만 적는다
        logger.warning("찾는 말 읽기 실패: %s", type(failure).__name__)
        return Read(Reading(conditions=SearchConditions(text=said)), False, True)


# ---------- 가격 ----------
_DIGITS = "일이삼사오육칠팔구"
_AMOUNT = (
    r"(?<![가-힣\d.,])(?:"
    r"(?P<man>\d[\d,]*(?:\.\d+)?)\s*만(?:\s*(?P<cheon>\d)\s*천)?(?:\s*원)?"
    r"|(?P<thousand>\d+)\s*천\s*원"
    rf"|(?P<tens>[{_DIGITS}]?십)?(?P<ones>[{_DIGITS}])?\s*만"
    rf"(?:\s*(?P<more>[{_DIGITS}])\s*천)?\s*원"
    rf"|(?P<only>[{_DIGITS}])?천\s*원"
    r"|(?P<won>\d[\d,]*)\s*원"
    r"|(?P<bare>\d{4,})(?=\s*(?:이하|이상|미만|초과|까지|부터))"
    r")"
)
_LIMIT = (
    r"(?:보다|을|를)?\s*(?:"
    r"(?P<most>이하|까지|안쪽|이내|안으로|안에서|내로|밑|아래|사이"
    r"|안\s*넘[가-힣]*|넘지\s*[않안말][가-힣]*)"
    r"|(?P<under>미만|싼|싸게|저렴한|저렴하게)"
    r"|(?P<least>이상|부터|넘는|넘게)"
    r"|(?P<over>초과|비싼)"
    r"|(?P<band>대(?!신))"
    r"|(?P<around>정도|쯤|내외|안팎|전후)"
    r")(?:(?:으로|로|의|인|에|에서|는|은)(?![가-힣]))?"
)
_PRICE = re.compile(rf"{_AMOUNT}\s*(?:{_LIMIT})?")


def _prices(said: str) -> tuple[str, dict[str, int]]:
    """가격을 읽고 그 말을 지운다."""
    # "5~10만 원"은 "5만원부터 10만 원", "5만 원에서 10만 원"은 "5만 원부터 10만 원"
    said = re.sub(r"(\d+)\s*[~–-]\s*(?=\d[\d,]*\s*만)", r"\1만원부터 ", said)
    said = re.sub(r"(?<=[만천원])\s*(?:[~–-]|에서)\s*(?=[\d가-힣])", "부터 ", said)
    limits: dict[str, int] = {}

    def take(match: re.Match[str]) -> str:
        amount = _amount(match)
        if match["under"]:
            limits["max_price"] = max(amount - 1, 0)
        elif match["least"]:
            limits["min_price"] = amount
        elif match["over"]:
            limits["min_price"] = amount + 1
        elif match["most"] or "min_price" in limits:  # "5만 원부터 10만 원"
            limits["max_price"] = amount
        elif match["band"]:  # 3만 원대는 39,999원까지, 10만 원대는 199,999원까지
            zeros = len(str(amount)) - len(str(amount).rstrip("0"))
            limits.update(min_price=amount, max_price=amount + 10**zeros - 1)
        else:  # "10만 원짜리", "10만 원쯤". 위아래로 20%를 함께 본다
            limits.update(min_price=amount * 8 // 10, max_price=amount * 12 // 10)
        return " "

    return _PRICE.sub(take, said), limits


# "20만 원으로 맞춰 줘"의 "으로"까지
_TOTAL = re.compile(
    rf"{_PRICE.pattern}(?P<tail>(?:으로|로|은|는|을|를|에)(?![가-힣]))?"
)


class Total(NamedTuple):
    amount: int
    after: str  # 그 가격 바로 뒤의 말


def totals(said: str) -> tuple[str, list[Total]]:
    """한 벌의 총액으로 읽고 그 말을 지운다. 대화로 부르는 코디(#104)의 예산이다.

    상품 하나의 가격과 달리 "20만 원"이나 "20만 원쯤"도 20만 원까지다. "이상"처럼
    아래쪽을 정하는 말은 쓸 곳이 없어 남겨 둔다.
    """
    found: list[Total] = []

    def take(match: re.Match[str]) -> str:
        if match["least"] or match["over"]:
            return match[0]
        amount = _amount(match) - bool(match["under"])
        found.append(Total(amount, (match["tail"] or "") + said[match.end() :]))
        return " "

    return _TOTAL.sub(take, said), found


def _amount(match: re.Match[str]) -> int:
    def number(text: str) -> float:
        return float(text.replace(",", ""))

    if match["man"]:
        return round(number(match["man"]) * 10_000) + int(match["cheon"] or 0) * 1_000
    if match["thousand"]:
        return int(match["thousand"]) * 1_000
    if match["won"] or match["bare"]:
        return int(number(match["won"] or match["bare"]))

    # 만 원, 오만 원, 십오만 원, 이만오천 원, 오천 원
    def digit(name: str, empty: int) -> int:
        said = (match[name] or "").rstrip("십")
        return _DIGITS.index(said) + 1 if said else empty

    if "만" in match[0]:
        tens = digit("tens", 1) * 10 if match["tens"] else 0
        count = tens + digit("ones", 0 if tens else 1)
        return count * 10_000 + digit("more", 0) * 1_000
    return digit("only", 1) * 1_000


# ---------- 낱말 ----------
def _either(value: ColorName) -> str:
    return f"{COLORS[value]}|{COLOR_WORDS[value]}"


# 붙여 쓴 말로 견준다. "비건 레더"처럼 띄어 쓴 말은 앞뒤를 붙여서도 본다
_SAID: list[tuple[str, str, str]] = [
    ("kinds", Kind.TSHIRT, "티"),
    *(("categories", part, said) for part, said in PARTS_SAID.items()),
    ("categories", Category.HAT, "모자"),
    ("categories", Category.LIP, "립메이크업"),
    (
        "categories",
        Shelf.BEAUTY,
        "뷰티|(?:기초|색조)?화장품|코스메틱|메이크업|스킨케어|헤어케어",
    ),
    *(("colors", color, _either(color)) for color in ColorName),
    ("fits", Fit.SLIM, "슬림핏?|슬림한|딱붙는"),
    ("fits", Fit.REGULAR, "레귤러핏?|정핏|기본핏"),
    ("fits", Fit.OVERSIZED, "오버핏|오버사이즈|루즈핏|루즈한|박시한|넉넉한"),
    ("patterns", Pattern.SOLID, "무지|민무늬|무늬없는"),
    ("patterns", Pattern.STRIPE, "줄무늬|스트라이프"),
    ("patterns", Pattern.CHECK, "체크(?:무늬)?"),
    ("patterns", Pattern.DOT, "물방울(?:무늬)?|땡땡이(?:무늬)?|도트(?:무늬)?"),
    ("patterns", Pattern.FLORAL, "꽃무늬|플로럴"),
    ("patterns", Pattern.GRAPHIC, "그래픽|프린팅?"),
    ("lengths", Length.SHORT, "짧은|숏|크롭"),
    ("lengths", Length.LONG, "긴|롱"),
    ("materials", Material.COTTON, "면|코튼"),
    ("materials", Material.LINEN, "리넨|린넨"),
    ("materials", Material.WOOL, "울|모직|양모"),
    ("materials", Material.DENIM, "데님"),
    ("materials", Material.LEATHER, "(?:천연|소)?가죽|레더"),
    ("materials", Material.FAUX_LEATHER, "(?:인조|비건|페이크)(?:가죽|레더)"),
    ("materials", Material.POLYESTER, "폴리(?:에스터)?"),
    ("materials", Material.NYLON, "나일론"),
    ("materials", Material.FLEECE, "기모"),
    ("moods", Mood.MINIMAL, "미니멀한?|심플한?|깔끔(?:한|하게)|군더더기없는"),
    ("moods", Mood.CASUAL, "캐주얼(?:한|하게)?|편한|편하게|데일리"),
    ("moods", Mood.STREET, "스트릿|스트리트|힙한"),
    ("moods", Mood.FORMAL, "단정(?:한|하게)|포멀(?:한|하게)?|격식있는"),
    ("moods", Mood.ROMANTIC, "로맨틱(?:한|하게)?|사랑스러운|여성스러운"),
    ("moods", Mood.SPORTY, "스포티(?:한|하게)?|활동적인|활동하기"),
    ("moods", Mood.VINTAGE, "빈티지한?|레트로한?"),
    # 재킷보다 좁은 말이라 이름에서 찾는다
    ("text", "블루종", "블루종"),
    *(("kinds", kind, sort.said) for kind, sort in KINDS.items()),
    # 찾을 때 뜻이 없는 말
    (
        "",
        "",
        (
            "때|입을|입는|입기|신을|신는|신기|멜|들|바를|쓸|갈|할|좋은|어울리는|예쁜"
            "|옷|상품|제품|것|거|걸|하나|좀|있는|있어요?|있나요?|느낌의?|스타일의?|같은"
            "|(?:찾아|보여|추천해|골라)?(?:줘요?|주세요|줄래요?)|추천|찾고|찾아요?|싶어요?"
        ),
    ),
]
_PIECES = [(name, value, re.compile(said)) for name, value, said in _SAID]
_AFTER = "은|는|이|가|을|를|도|만|의|로|으로|에|요|이요|인|중에서?|이고|짜리"
_LINK = "이나|나|이랑|랑|와|과|하고|또는|아니면"
_NOT = "말고|빼고|제외(?:하고|한)?|아닌|아니고|없는|없이|대신|싫[가-힣]*"
_END = re.compile(rf"(?:{_AFTER}|(?P<link>{_LINK}))?(?P<no>{_NOT})?(?:요|는)?")
_NO_WORD = re.compile(rf"(?:{_NOT})(?:요|는)?")
_NO_END = re.compile(rf".+(?:{_NOT})")
_PRICE_LEFT = re.compile(r".*[\d백천만억]\s*원.*|이하|이상|미만|초과")
_LINK_WORD = re.compile(_LINK)


class _Word:
    """찾는 말의 낱말 하나."""

    def __init__(self, said: str, found: list[tuple[str, str]] | None) -> None:
        self.said = said
        self.found = found  # null이면 모르는 말이다
        self.linked = False  # 뒷말과 "이나", "랑"으로 이어진다
        self.dropped = False  # 빼라고 한 말이다


def _words(said: str) -> tuple[dict[str, list[str]], list[str], list[str]]:
    """아는 말, 모르는 말, 못 쓴 말로 나눈다."""
    raw = re.findall(r"[^\s,.!?~·'\"“”‘’()/]+", said)
    words: list[_Word] = []
    at = 0
    while at < len(raw):
        if words and _NO_WORD.fullmatch(raw[at]):
            words[-1].dropped = True
            words[-1].said += f" {raw[at]}"
            at += 1
            continue
        if words and _LINK_WORD.fullmatch(raw[at]):
            words[-1].linked = True
            at += 1
            continue
        pair = raw[at : at + 2]
        # "긴 치마"는 긴 옷이 아니라 긴 치마다
        joined = _split("".join(pair), whole=True) if len(pair) == 2 else None
        words.append(joined or _split(raw[at]) or _unknown(raw[at]))
        if joined:
            words[-1].said = " ".join(pair)
        at += 2 if joined else 1
    # "검정이나 남색 말고"는 둘 다 빼라는 말이다
    for before, after in reversed(list(pairwise(words))):
        before.dropped |= before.linked and after.dropped

    found: dict[str, list[str]] = {}
    for word in words:
        for name, value in word.found or ():
            if name and not word.dropped and value not in found.setdefault(name, []):
                found[name].append(value)
    unknown = [w.said for w in words if w.found is None and not w.dropped]
    return found, unknown, [w.said for w in words if w.dropped]


def _unknown(said: str) -> _Word:
    word = _Word(said, None)
    # 읽지 못한 가격을 단어로 찾으면 조건을 지킨 것처럼 보인다. 못 썼다고 알린다
    word.dropped = bool(_NO_END.fullmatch(said) or _PRICE_LEFT.fullmatch(said))
    return word


def _split(said: str, whole: bool = False) -> _Word | None:
    """아는 말로만 끝까지 나눌 수 있어야 안다. '면접'을 '면'으로 읽지 않는다."""
    found: list[tuple[str, str]] = []
    at = 0
    while at < len(said):
        if found and (end := _END.fullmatch(said, at)):
            word = _Word(said, found)
            word.linked = bool(end["link"])
            word.dropped = bool(end["no"])
            return word
        piece = next(
            (
                (name, value, stop)
                for stop in range(len(said), at, -1)
                for name, value, pattern in _PIECES
                if pattern.fullmatch(said, at, stop)
            ),
            None,
        )
        if piece is None or (whole and found):
            return None
        name, value, at = piece
        found.append((name, value))
    return _Word(said, found)


def attributes_of(conditions: SearchConditions) -> dict[str, tuple[Any, ...]]:
    """순서에만 쓰는 속성. 색인의 필드 이름 → 값."""
    return {
        "fit": conditions.fits,
        "pattern": conditions.patterns,
        "length": conditions.lengths,
        "materials": conditions.materials,
        "moods": conditions.moods,
    }
