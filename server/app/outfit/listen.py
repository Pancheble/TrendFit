"""코디를 고치는 말을 할 일로 바꾼다.

**지금은 정해 둔 말만 알아듣는 예시다.** LLM이 생기면(#66) `understand`만 바꿔 끼운다.
어느 쪽이든 `Heard`만 만들고, 고정과 예산과 재고는 코드가 지킨다(edit.py).

"재킷은 그대로, 청바지 대신 치마로"처럼 칸과 할 일을 짝짓는다. 말을 앞에서부터 아는
조각으로만 끝까지 나눌 수 있어야 알아들은 것이다. "안 바꾸면 안 돼"나 "치마는 별로"처럼
모르는 조각이 하나라도 남으면 뜻이 뒤집힐 수 있어서, 아는 부분만 골라 바꾸지 않고
한 말 전체를 반영하지 않는다.
"""

import re
from enum import StrEnum
from typing import NamedTuple, Self

from pydantic import BaseModel, ConfigDict, model_validator

from app.contract import Category, ColorName


class Kind(StrEnum):
    """칸 안의 종류. 공통 속성에 없어서 상품 이름으로 가른다."""

    JACKET = "jacket"
    COAT = "coat"
    PUFFER = "puffer"
    FLEECE = "fleece"
    TSHIRT = "tshirt"
    SHIRT = "shirt"
    KNIT = "knit"
    HOODIE = "hoodie"
    PANTS = "pants"
    JEANS = "jeans"
    SLACKS = "slacks"
    SHORTS = "shorts"
    SKIRT = "skirt"
    MINI_SKIRT = "mini_skirt"
    LONG_SKIRT = "long_skirt"
    SNEAKERS = "sneakers"
    LOAFERS = "loafers"
    BOOTS = "boots"
    TINT = "tint"
    LIPSTICK = "lipstick"


class Sort(NamedTuple):
    part: Category
    label: str
    said: str  # 사람이 부르는 말
    named: str  # 상품 이름에 있으면 이 종류다


C = Category
KINDS: dict[Kind, Sort] = {
    Kind.JACKET: Sort(C.OUTER, "재킷", "재킷|자켓|블루종", "재킷|자켓|블루종"),
    Kind.COAT: Sort(C.OUTER, "코트", "코트", "코트"),
    Kind.PUFFER: Sort(C.OUTER, "패딩", "패딩", "패딩"),
    Kind.FLEECE: Sort(C.OUTER, "후리스", "후리스|플리스", "후리스"),
    Kind.TSHIRT: Sort(C.TOP, "티셔츠", "(?:반소매|반팔)?티셔츠|반팔티?", "티셔츠"),
    Kind.SHIRT: Sort(C.TOP, "셔츠", "셔츠|남방", "(?<!티)셔츠"),
    Kind.KNIT: Sort(C.TOP, "니트", "니트|스웨터", "니트|스웨터"),
    Kind.HOODIE: Sort(C.TOP, "후드", "후드티?|후디", "후드|후디"),
    Kind.PANTS: Sort(C.BOTTOM, "바지", "바지|팬츠", "바지|슬랙스|팬츠|쇼츠"),
    Kind.JEANS: Sort(C.BOTTOM, "청바지", "청바지|데님바지", "청바지"),
    Kind.SLACKS: Sort(C.BOTTOM, "슬랙스", "슬랙스", "슬랙스"),
    Kind.SHORTS: Sort(C.BOTTOM, "반바지", "반바지|쇼츠", "반바지|쇼츠"),
    Kind.SKIRT: Sort(C.BOTTOM, "치마", "치마|스커트", "치마|스커트"),
    Kind.MINI_SKIRT: Sort(
        C.BOTTOM, "짧은 치마", "(?:짧은|미니)(?:치마|스커트)", "미니 ?(?:치마|스커트)"
    ),
    Kind.LONG_SKIRT: Sort(
        C.BOTTOM, "긴 치마", "(?:긴|롱)(?:치마|스커트)", "롱 ?(?:치마|스커트)"
    ),
    Kind.SNEAKERS: Sort(C.SHOES, "운동화", "운동화|스니커즈", "운동화|스니커즈"),
    Kind.LOAFERS: Sort(C.SHOES, "로퍼", "로퍼", "로퍼"),
    Kind.BOOTS: Sort(C.SHOES, "부츠", "(?:앵클)?부츠", "부츠"),
    Kind.TINT: Sort(C.LIP, "틴트", "틴트", "틴트"),
    Kind.LIPSTICK: Sort(C.LIP, "립스틱", "립스틱", "립스틱"),
}
PARTS_SAID = {
    C.OUTER: "아우터|겉옷|외투",
    C.TOP: "상의|윗옷",
    C.BOTTOM: "하의|아래옷",
    C.DRESS: "원피스",
    C.SHOES: "신발",
    C.BAG: "가방",
    C.LIP: "립",
}
# 맨 앞이 화면에 쓰는 이름이다
COLORS = {
    ColorName.BLACK: "검은색|검정색?|검은|까만색?|블랙",
    ColorName.WHITE: "흰색|흰|하얀색?|화이트",
    ColorName.GRAY: "회색|그레이",
    ColorName.BEIGE: "베이지색|베이지",
    ColorName.BROWN: "갈색|브라운",
    ColorName.KHAKI: "카키색|카키",
    ColorName.NAVY: "남색|네이비",
    ColorName.BLUE: "파란색|파란|파랑색?|블루",
    ColorName.GREEN: "초록색|초록|녹색|그린",
    ColorName.YELLOW: "노란색|노란|노랑색?",
    ColorName.ORANGE: "주황색|주황|오렌지색?",
    ColorName.RED: "빨간색|빨간|빨강색?|레드",
    ColorName.PINK: "분홍색|분홍|핑크색?",
    ColorName.PURPLE: "보라색|보라|퍼플",
}


def color_name(color: ColorName) -> str:
    return COLORS[color].split("|")[0]


class Want(BaseModel):
    """칸 하나를 무엇으로 바꿀지. 정하지 않은 것은 무엇이든 된다."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    part: Category
    kind: Kind | None = None
    color: ColorName | None = None
    without: Kind | None = None  # "치마 말고 다른 걸로"의 치마
    # "청바지 바꿔 줘"나 "청바지 대신 치마로"의 청바지. 지금 입은 것과 다를 수 있다
    was: Kind | None = None

    @model_validator(mode="after")
    def of_part(self) -> Self:
        for kind in (self.kind, self.without, self.was):
            if kind and KINDS[kind].part is not self.part:
                raise ValueError("칸과 종류가 맞지 않아요")
        return self


class Rest(StrEnum):
    """따로 말하지 않은 칸을 모두 어떻게 할지."""

    KEEP = "keep"
    SWAP = "swap"


class Heard(NamedTuple):
    keep: frozenset[Category] = frozenset()  # 고정한다
    release: frozenset[Category] = frozenset()  # 고정을 푼다
    swaps: tuple[Want, ...] = ()
    rest: Rest | None = None
    apart: frozenset[Category] = frozenset()  # "신발 빼고 다"의 신발
    release_all: bool = False
    unknown: tuple[str, ...] = ()  # 알아듣지 못한 말. 있으면 나머지는 비어 있다


# ---------- 조각 ----------
class T(StrEnum):
    THING = "thing"  # 재킷, 하의
    COLOR = "color"
    OTHER = "other"  # 다른
    PRON = "pron"  # 걸(로), 거
    ALL = "all"  # 다, 나머지
    PLAIN = "plain"  # 은, 를, 도
    TO = "to"  # 로
    INSTEAD = "instead"  # 대신
    NOT = "not"  # 말고
    EXCEPT = "except"  # 빼고
    KEEP = "keep"
    RELEASE = "release"
    SWAP = "swap"  # 바꿔 줘. 앞의 것은 지금 입은 것이다
    SHOW = "show"  # 보여 줘. 앞의 것은 바꿀 것이다
    DO = "do"  # (치마로) 해 줘
    THIS = "this"  # 이, 그
    FILLER = "filler"
    COMMA = "comma"


PLEASE = "(?:줘요?|주세요|줄래요?|줄수있어요?|주고)"
DOING = f"(?:해{PLEASE}|하고)"
WORDS: list[tuple[T, object, str]] = [
    *((T.THING, (KINDS[kind].part, kind), KINDS[kind].said) for kind in KINDS),
    *((T.THING, (part, None), said) for part, said in PARTS_SAID.items()),
    *((T.COLOR, color, said) for color, said in COLORS.items()),
    (T.OTHER, None, "다른|딴"),
    (T.PRON, None, "거|것|걸|건"),
    (T.ALL, None, "나머지|전부다?|모두다?|싹다?|다"),
    (T.PLAIN, None, "은|는|이|가|을|를|도|만|이?랑|하고|과|와"),
    (T.TO, None, "(?:으로|로)(?:하고)?"),
    (T.INSTEAD, None, "대신에?"),
    (T.NOT, None, "말고는?"),
    (T.EXCEPT, None, "빼고는?|제외하고는?"),
    (
        T.KEEP,
        None,
        (
            "그대로(?:요|고|예요|가좋아요?|두고싶어요?|두고|둘래요?|둘게요?|둬요?"
            f"|(?:놔)?둬{PLEASE}|놔둬요?|놔두고|유지{DOING}?|입을래요?|입고|{DOING})?"
            f"|(?:놔)?두고|놔둬{PLEASE}?|냅둬|남겨(?:{PLEASE}|두고|둬)"
            f"|유지{DOING}?|고정(?:{DOING}|할게요?|할래요?|시켜{PLEASE})?"
        ),
    ),
    # 바꾸지 말라는 말. 통째로 알아들어야 "바꾸"만 읽고 거꾸로 하지 않는다
    (
        T.KEEP,
        None,
        (
            "바꾸지(?:는|도)?(?:마요?|마세요|말고|말자|말아요|말아줘요?|말아주세요"
            "|않을래요?|않고)|바꿔주지(?:마요?|마세요|말고)"
            "|안바꿔요?|안바꿀래요?|안바꿀거(?:야|예요)|안바꾸고(?:싶어요?)?"
            "|안바꿔도(?:돼요?|괜찮아요?)|바꾸고싶지는?않아요?|바꾸면안돼요?"
            "|바꿀필요는?없어요?"
        ),
    ),
    (
        T.RELEASE,
        None,
        (
            f"고정(?:은|을)?(?:풀어{PLEASE}?|풀고|풀래요?|해제{DOING}?|취소{DOING}?"
            "|하지(?:마요?|마세요|말고|말아줘요?|말아주세요)|안해도돼요?)"
        ),
    ),
    (
        T.SWAP,
        None,
        (
            f"바꿔(?:{PLEASE}|봐요?|봐{PLEASE}|보자|보고싶어요?|볼래요?|서보여{PLEASE})?"
            "|바꾸고(?:싶어요?|싶은데요?)?|바꿀래요?|바꿀게요?|바꾸자"
            f"|바꿨으면(?:좋겠어요?|해요?)|교체{DOING}?|변경{DOING}?"
        ),
    ),
    (T.SHOW, None, f"(?:보여|추천해|골라|찾아){PLEASE}"),
    (
        T.DO,
        None,
        (
            f"해{PLEASE}|할래요?|하자|할게요?|하고싶어요?|입을래요?|입고싶어요?"
            "|부탁해요?|줘|주세요"
        ),
    ),
    (T.THIS, None, "이|그|저|지금"),
    (T.FILLER, None, "좀|그냥|음+|그럼|그러면|그리고|이제|일단|제발|네|응|한번"),
    (T.COMMA, None, ","),
]
PIECES = [(kind, value, re.compile(said)) for kind, value, said in WORDS]
LONGEST = 16  # 가장 긴 조각의 글자 수보다 넉넉하다
VERBS = {T.KEEP, T.RELEASE, T.SWAP, T.SHOW, T.DO}
ASKS = re.compile(r"줄래|줄수있")  # 물음표가 붙어도 부탁이다


class Piece(NamedTuple):
    type: T
    value: object
    text: str
    spaced: bool  # 앞에서 띄어 썼다


class Group(NamedTuple):
    """칸을 가리키는 말 하나. "다른 검은 치마로"."""

    part: Category | None
    kind: Kind | None
    color: ColorName | None
    other: bool
    all: bool
    role: T  # PLAIN, TO, INSTEAD, NOT, EXCEPT


class Unclear(Exception):
    """뜻을 하나로 정할 수 없는 말."""


# ---------- 읽기 ----------
def understand(said: str) -> Heard:
    keep: set[Category] = set()
    release: set[Category] = set()
    apart: set[Category] = set()
    swaps: dict[Category, Want] = {}
    rests: set[Rest] = set()
    release_all = False
    unknown = []
    for sentence, asked in _sentences(said):
        try:
            for groups, verb in _clauses(_pieces(sentence, asked)):
                if any(g.role in (T.INSTEAD, T.NOT, T.EXCEPT) for g in groups) and any(
                    g.all for g in groups
                ):
                    rest, but = _all_but(groups, verb)
                    rests.add(rest)
                    apart |= but
                elif verb in (T.KEEP, T.RELEASE):
                    parts = _parts(groups)
                    if parts is not None:
                        (keep if verb is T.KEEP else release).update(parts)
                    elif verb is T.KEEP:
                        rests.add(Rest.KEEP)
                    else:
                        release_all = True
                else:
                    for want in _wants(groups, verb):
                        if want is None:
                            rests.add(Rest.SWAP)
                        elif want.part in swaps:  # 한 칸을 두 가지로 바꾸라고 했다
                            raise Unclear
                        else:
                            swaps[want.part] = want
        except Unclear:
            unknown.append(sentence.strip())
    clash = keep & (swaps.keys() | release) or len(rests) > 1
    nothing = not (keep or release or swaps or rests or release_all)
    if unknown or clash or nothing:
        return Heard(unknown=tuple(unknown) or (said.strip(),))
    return Heard(
        frozenset(keep),
        frozenset(release),
        tuple(swaps.values()),
        next(iter(rests), None),
        frozenset(apart),
        release_all,
    )


def _sentences(said: str) -> list[tuple[str, bool]]:
    """문장과, 물음표로 끝났는지."""
    found = re.findall(r"([^.!?~\n]+)([.!?~\n]*)", said)
    return [(text, "?" in end) for text, end in found if text.strip()]


def _pieces(sentence: str, asked: bool) -> list[Piece]:
    """아는 조각으로 끝까지 나눈다. 가장 긴 것부터 맞춘다."""
    text, spaced = "", set()
    for word in re.sub(",", " , ", sentence).split():
        spaced.add(len(text))
        text += word
    pieces: list[Piece] = []
    at = 0
    while at < len(text):
        # 조사는 앞말에 붙여 쓴다. "그만 바꿔"의 "만"을 조사로 읽지 않는다
        particle = at not in spaced and _noun(pieces)
        found = next(
            (
                (kind, value, end)
                for end in range(min(at + LONGEST, len(text)), at, -1)
                for kind, value, said in PIECES
                if (particle or kind is not T.PLAIN) and said.fullmatch(text, at, end)
            ),
            None,
        )
        if found is None:
            raise Unclear
        kind, value, end = found
        pieces.append(Piece(kind, value, text[at:end], at in spaced))
        at = end
    verbs = [piece.text for piece in pieces if piece.type in VERBS]
    if asked and not (verbs and ASKS.search(verbs[-1])):
        raise Unclear  # "치마로 바꿀까?"는 바꿔 달라는 말이 아니다
    return pieces


def _noun(pieces: list[Piece]) -> bool:
    return bool(pieces) and pieces[-1].type in (
        T.THING,
        T.COLOR,
        T.PRON,
        T.ALL,
        T.PLAIN,
    )


def _clauses(pieces: list[Piece]) -> list[tuple[list[Group], T]]:
    """칸들과 그 칸에 할 일로 묶는다. "치마로"는 뒤에 할 일이 없어도 바꾸는 말이다."""
    clauses: list[tuple[list[Group], T]] = []
    groups: list[Group] = []
    before: T | None = None  # 방금 끝난 말
    at = 0
    while at < len(pieces):
        kind = pieces[at].type
        if kind in (T.FILLER, T.COMMA):
            at += 1
            continue
        if kind is T.THIS:
            at += 1
            # "이 재킷"처럼 무엇을 가리킬 때만 흘려듣는다
            if at == len(pieces) or pieces[at].type not in (T.THING, T.COLOR):
                raise Unclear
            continue
        if kind in VERBS:
            if groups:
                clauses.append((groups, kind))
            elif before is T.RELEASE and kind is T.SWAP:  # "재킷 고정 풀고 바꿔 줘"
                clauses.append((clauses[-1][0], kind))
            elif not (before is T.TO and kind in (T.SWAP, T.SHOW, T.DO)):
                raise Unclear
            groups, before = [], kind
            at += 1
            continue
        group, at = _group(pieces, at)
        groups.append(group)
        before = None
        if group.role is T.TO:
            clauses.append((groups, T.DO))
            groups, before = [], T.TO
    if groups:
        raise Unclear  # 할 일을 말하지 않았다
    return clauses


def _group(pieces: list[Piece], at: int) -> tuple[Group, int]:
    def take(*kinds: T) -> Piece | None:
        nonlocal at
        if at < len(pieces) and pieces[at].type in kinds:
            at += 1
            return pieces[at - 1]
        return None

    other = take(T.OTHER) is not None
    color = take(T.COLOR)
    noun = take(T.THING, T.PRON, T.ALL)
    if noun is None and (color is None or other):
        raise Unclear
    if noun and noun.type is T.ALL and (other or color):
        raise Unclear
    if noun and noun.type is T.PRON and not (other or color):
        raise Unclear  # "이걸로"가 무엇인지 모른다
    part, kind = None, None
    if noun and noun.type is T.THING:
        assert isinstance(noun.value, tuple)
        part, kind = noun.value
    while take(T.PLAIN) or (noun and noun.type is T.ALL and take(T.ALL)):
        pass  # "나머지는 다"도 하나로 본다
    role = take(T.TO, T.INSTEAD, T.NOT, T.EXCEPT)
    group = Group(
        part=part,
        kind=kind,
        color=ColorName(str(color.value)) if color else None,
        other=other,
        all=noun is not None and noun.type is T.ALL,
        role=role.type if role else T.PLAIN,
    )
    return group, at


# ---------- 뜻 ----------
def _all_but(groups: list[Group], verb: T) -> tuple[Rest, set[Category]]:
    """몇 칸만 빼고 모두. "재킷 말고 다 바꿔 줘", "신발 빼고 다 그대로"."""
    *but, last = groups
    rest = {T.KEEP: Rest.KEEP, T.SWAP: Rest.SWAP}.get(verb)
    if rest is None or not last.all or last.role is not T.PLAIN:
        raise Unclear
    # "재킷이랑 신발 빼고"는 마지막에만 "빼고"가 붙는다
    if but[-1].role not in (T.NOT, T.EXCEPT) or any(
        g.role is not T.PLAIN for g in but[:-1]
    ):
        raise Unclear
    return rest, {_plain_part(group) for group in but}


def _plain_part(group: Group) -> Category:
    if group.part is None or group.other:
        raise Unclear
    return group.part


def _parts(groups: list[Group]) -> set[Category] | None:
    """그대로 두거나 고정을 풀 칸. 모두면 None이다."""
    if any(group.role is not T.PLAIN for group in groups):
        raise Unclear
    if len(groups) == 1 and groups[0].all:
        return None
    return {_plain_part(group) for group in groups}


def _wants(groups: list[Group], verb: T) -> list[Want | None]:
    """바꿀 칸. None은 따로 말하지 않은 칸 모두다."""
    if any(group.role is T.EXCEPT for group in groups):
        raise Unclear  # "립 빼고 치마로"는 립을 없애라는 말일 수 있다
    *others, last = groups
    if last.role is T.TO:
        return [_target(others, last)]
    nots = [group for group in groups if group.role is not T.PLAIN]
    plain = [group for group in groups if group.role is T.PLAIN]
    if verb is T.DO or not plain or last.role is not T.PLAIN:
        raise Unclear  # "치마 말고 바꿔 줘"는 무엇으로 바꿀지 모른다
    if nots:
        if len(nots) > 1 or len(plain) > 1:
            raise Unclear
        if _plain_part(nots[0]) is last.part:  # "치마 말고 바지 보여 줘"
            return [_target(nots, last)]
        if verb is T.SHOW:
            raise Unclear
        # "재킷 말고 바지 바꿔 줘"
    if verb is T.SHOW:  # "검은 치마 보여 줘"
        return [_target([], group) for group in plain]
    if len(plain) == 1 and last.all:
        return [None]
    if any(group.color for group in plain):
        raise Unclear  # "검은 바지 바꿔 줘"는 지금 것인지 바꿀 것인지 모른다
    wants: list[Want | None] = []
    for group in plain:
        if group.part is None:
            raise Unclear
        if group.other:  # "다른 치마 바꿔 줘"의 치마는 바꿀 것이다
            wants.append(_target([], group))
        else:
            wants.append(Want(part=group.part, was=group.kind))
    return wants


def _target(others: list[Group], to: Group) -> Want | None:
    """others 대신 to로 바꾼다. 둘은 같은 칸이어야 한다."""
    if to.all or len(others) > 1:
        raise Unclear
    old = others[0] if others else None
    if old and old.all:  # "나머지는 다른 걸로"
        if to.part or to.color or old.role is not T.PLAIN:
            raise Unclear
        return None
    if old and (old.part is None or old.other):
        raise Unclear
    dropped = old is not None and old.role is not T.PLAIN
    if to.part:
        if old and old.part is not to.part:
            raise Unclear  # "재킷 대신 치마로"
        kind = to.kind
    elif old is None:
        raise Unclear  # "검은색으로"만으로는 어느 칸인지 모른다
    else:
        if dropped and (old.color or old.kind is None):
            raise Unclear  # "신발 말고 다른 걸로"
        # "치마는 검은색으로"는 검은 치마다. "치마는 다른 걸로"는 무엇이든 된다
        kind = old.kind if to.color and not dropped else None
    part = to.part or (old and old.part)
    assert part is not None
    without = None
    if old and dropped:
        if old.color and not (to.kind and to.kind is not old.kind) and not to.color:
            raise Unclear  # "검은 치마 말고 치마로"의 검은색을 빼는 조건은 없다
        if (old.kind, old.color) == (to.kind, to.color) and not to.other:
            raise Unclear  # "치마 말고 치마로"
        if kind is None and not old.color:
            without = old.kind
    was = old.kind if old and to.kind else None
    return Want(part=part, kind=kind, color=to.color, without=without, was=was)
