"""같은 성분의 다른 이름을 하나로 묶는다. 사전은 dictionary.py에 있다.

두 가지를 구별한다.
- **같은 성분**: 정제수, Aqua, Water처럼 이름만 다르다. INCI 이름 하나로 묶는다.
- **묶음**: 히알루론산과 소듐하이알루로네이트처럼 다른 성분이지만 사람들이 한 이름으로
  부른다. 조건에서만 함께 찾고, 전성분에는 저마다의 이름으로 남긴다.

사전에 없는 이름은 비슷한 것으로 추측하지 않고 모른다고 한다.
"""

import re
from collections.abc import Iterable
from typing import NamedTuple

from app.cosmetics.dictionary import GROUP_RULES, GROUPS, NAMES, SAID
from app.cosmetics.inci import FRAGRANT, OTHER_WORDS, OTHERS, US_COLORS
from app.cosmetics.parse import aside, key, outside, split

PARENTHESES = re.compile(r"\([^()]*\)")
# 기른 방법이지 다른 성분이 아니다. Organic Beeswax
ORGANIC = re.compile(r"^\W*(?:certified\s+)?organic\s+", re.IGNORECASE)
# 괄호 안에서 성분을 잇는 말. Limonene and Linalool
AND = re.compile(
    r"\s+(?:and|et|und|및)\s+|\s*[&+]\s*|(?<=[가-힣])[와과]\s+", re.IGNORECASE
)
# 색소 번호. 번호가 곧 그 색소라서 사전에 없어도 어느 것인지 안다. "Cl"은 잘못 읽은 것이다
COLOR_NUMBER = re.compile(r"\bC\.?[Il]\.?\s*(\d{5})(?::\d)?(?!\d)")
# 번호 옆에 붙는 색 이름. 이 밖의 말이 섞이면 다른 성분일 수 있어 모른다고 한다
COLOR_WORDS = re.compile(
    r"(?:\W|_|\d|ext|f?d&c|no|lake|aluminum|red|yellow|blue|orange|violet|black"
    r"|brown|white|iron|oxides?|titanium|dioxide|zinc|tin|mica|ultramarines?|manganese"
    r"|bismuth|oxychloride|carmine|cochineal|ferric|ammonium|ferrocyanide|chromium"
    r"|hydroxide|greens?|powder|annatto|beta.carotene|caramel)*+",  # 되돌아가지 않는다. 겹치는 말이 있으면 긴 글에서 멈춘다
    re.IGNORECASE,
)

# 쉼표 없이 성분을 가르는 데 쓰인 부호. 이름 속에도 나와서 아는 성분이 나올 때만 나눈다
LOOSE = re.compile(r"\s+[-–—·•]\s+|\s*\|\s*|\.\s+|\.?\s*\*+\s*(?=\w)")
# 이름만 늘어놓은 글에서 이름 사이에 올 수 있는 것
BETWEEN = re.compile(r"[\W_]*(?:and|et|und|및|e|y)?[\W_]*", re.IGNORECASE)
# 다른 성분의 이름 앞뒤에 붙는 말. PEG-8 Beeswax나 Arginine PCA는 한 성분이라 나누지 않는다
AFFIX = re.compile(r"\W*(?:(?:PEG|PPG|PEG/PPG)[\s\d/-]+|PCA|[MDT]EA)\W*", re.IGNORECASE)
LONGEST_NAME = 9  # 이어 붙인 이름을 찾을 때 한 이름으로 볼 낱말 수
LONGEST_LIST = 200  # 이어 붙인 글로 볼 낱말 수. 더 길면 안내 글이라 나누지 않는다


class Read(NamedTuple):
    """전성분에서 읽은 성분 하나."""

    raw_name: str
    ingredient: str | None  # INCI 이름. 모르는 이름이면 None
    may_contain: bool


class Ingredient(NamedTuple):
    inci: str
    korean: str  # 화면에 보이는 이름
    aliases: tuple[str, ...]


class Term(NamedTuple):
    """조건으로 말할 수 있는 것. 묶음이거나 성분 하나다."""

    key: str
    name: str
    aliases: tuple[str, ...]
    ingredients: tuple[str, ...]


def _lines(text: str) -> dict[str, Ingredient]:
    rows = [line.split("; ") for line in text.strip().splitlines()]
    return {inci: Ingredient(inci, inci, tuple(aliases)) for inci, *aliases in rows}


def _us_colors() -> dict[str, Ingredient]:
    """색소 번호와, 미국 전성분에 적히는 FD&C Yellow No. 5 Lake 같은 이름."""
    names: dict[str, list[str]] = {}
    for color, number in US_COLORS.items():
        name, _, digits = color.rpartition(" ")
        spelled = [color, f"{name} No. {digits}"] if digits.isdigit() else [color]
        names.setdefault(number, []).extend(
            f"{before}{word}{after}"
            for word in spelled
            for before in ("", "FD&C ", "D&C ")
            for after in ("", " Lake", " Aluminum Lake")
        )
    return {
        number: Ingredient(number, number, (*aliases, *OTHER_WORDS.get(number, ())))
        for number, aliases in names.items()
    }


_FRAGRANT = _lines(FRAGRANT)
_COLORS = _us_colors()
INGREDIENTS = (
    _COLORS
    | _lines(OTHERS)
    | _FRAGRANT
    | {
        inci: Ingredient(
            inci,
            korean,
            (
                *aliases,
                *OTHER_WORDS.get(inci, ()),
                *(_COLORS[inci].aliases if inci in _COLORS else ()),
            ),
        )
        for inci, korean, *aliases in NAMES
    }
)


def shown(inci: str) -> str:
    """화면에 보이는 이름. 사전에 없는 색소는 번호 그대로다."""
    return INGREDIENTS[inci].korean if inci in INGREDIENTS else inci


def _members(group: str) -> tuple[str, ...]:
    """묶음에 드는 성분. 손으로 적은 것에, 이름의 규칙에 맞는 것을 더한다."""
    named = GROUPS[group][2]
    rule = re.compile(GROUP_RULES.get(group, r"(?!)"), re.IGNORECASE)
    found = [i for i in INGREDIENTS if rule.search(i)]
    more = _FRAGRANT if group == "fragrances" else ()
    return tuple(dict.fromkeys((*named, *found, *more)))


MEMBERS = {group: _members(group) for group in GROUPS}
_GROUP_WORDS = re.compile("|".join(GROUP_RULES.values()), re.IGNORECASE)


def _index(names: Iterable[tuple[str, str]]) -> dict[str, str]:
    """이름 → 가리키는 것. 한 이름이 둘을 가리키면 묶음이 틀린 것이라 멈춘다."""
    found: dict[str, str] = {}
    for name, target in names:
        name_key = key(name)
        if not name_key or found.setdefault(name_key, target) != target:
            raise ValueError(
                f"{name}: {found.get(name_key)}와 {target}을 함께 가리킨다"
            )
    return found


_BY_NAME = _index(
    (name, item.inci)
    for item in INGREDIENTS.values()
    for name in (item.inci, item.korean, *item.aliases)
)


def _spoken(inci: str) -> tuple[str, ...]:
    return (inci, *INGREDIENTS[inci].aliases, *SAID.get(inci, ()))


# 묶음과 이름이 같은 성분은 따로 고르게 하지 않는다. "향료"가 둘이면 리모넨이 든 상품에
# 향료가 없다고 말하게 된다
_MERGED = {
    inci: group
    for group, (name, _, _) in GROUPS.items()
    for inci in MEMBERS[group]
    if key(INGREDIENTS[inci].korean) == key(name)
}

TERMS = {
    group: Term(
        group,
        name,
        (
            *aliases,
            *(n for i in MEMBERS[group] if _MERGED.get(i) == group for n in _spoken(i)),
        ),
        MEMBERS[group],
    )
    for group, (name, aliases, _) in GROUPS.items()
} | {
    inci: Term(inci, item.korean, _spoken(inci), (inci,))
    for inci, item in INGREDIENTS.items()
    if inci not in _MERGED
}


def _said(grouped: bool) -> dict[str, str]:
    return _index(
        (name, term.key)
        for term in TERMS.values()
        if (term.key in GROUPS) is grouped
        for name in (term.name, *term.aliases)
    )


_GROUPS_SAID, _INGREDIENTS_SAID = _said(True), _said(False)


# 글꼴에 따라 똑같이 보이는 글자. 사진을 읽으며 Seed Oil이 Seed OlL이 된다. 같게 보았을 때
# 가리키는 성분이 둘이면 쓰지 않는다
_LOOKS_SAME = str.maketrans("l10", "iio")


def _look_alikes() -> dict[str, str]:
    seen: dict[str, set[str]] = {}
    for name_key, inci in _BY_NAME.items():
        seen.setdefault(name_key.translate(_LOOKS_SAME), set()).add(inci)
    return {look: found.pop() for look, found in seen.items() if len(found) == 1}


_BY_LOOK = _look_alikes()


def _known(name: str) -> str | None:
    name_key = key(name)
    return _BY_NAME.get(name_key) or _BY_LOOK.get(name_key.translate(_LOOKS_SAME))


def match(name: str) -> str | None:
    """성분 이름 하나를 INCI 이름으로 바꾼다. 확실하지 않으면 None이다."""
    name = ORGANIC.sub("", name)
    if found := _known(name):
        return found
    bare = PARENTHESES.sub(" ", name)
    if found := _known(bare):
        return found
    # Aqua/Water/Eau처럼 늘어놓은 이름은 모두 같은 성분일 때만 받는다
    same = _slashed(bare)
    if len(same) == 1 and (found := same.pop()):
        return found
    # CI 17200 / RED 33처럼 번호에 색 이름이 붙은 것
    numbers = set(COLOR_NUMBER.findall(name))
    if len(numbers) != 1 or not COLOR_WORDS.fullmatch(COLOR_NUMBER.sub("", name)):
        return None
    number = f"CI {numbers.pop()}"
    found = _BY_NAME.get(key(number), number)
    # CI 42090 (Blue 2)처럼 번호와 색 이름이 서로 다르면 어느 쪽인지 알 수 없다. 산화철은 셋을
    # 함께 부르는 이름이라 CI 77499 / Iron Oxides는 번호를 따른다
    said = {_BY_NAME.get(key(part)) for part in re.split(r"[/()]", name)}
    if found in MEMBERS["iron_oxides"]:
        said.discard("Iron Oxides")
    return found if said <= {None, found} else None


def read(raw: str) -> list[Read]:
    """전성분 글을 나누고 저마다 이름을 묶는다."""
    found = []
    for name, may_contain in split(raw):
        for loose in _loosen(name):
            for part in _uncover(loose):
                if key(part):  # "(Linalool, Limonene)"처럼 괄호 앞에 이름이 없는 것
                    found.append(Read(part, match(part), may_contain))
    return found


def _loosen(name: str) -> list[str]:
    """쉼표 없이 적은 성분을 나눈다. 버리는 글은 없고, 나눌 근거가 없으면 그대로 둔다."""
    if match(name):
        return [name]
    parts: list[str] = []
    for part in outside(name, LOOSE):
        # 줄 끝에서 끊긴 "Fra - grance"는 붙여야 아는 이름이 된다
        if parts and not match(part) and match(whole := parts[-1] + part):
            parts[-1] = whole
        elif key(part) and not aside(part):
            parts.append(part)
    if len(parts) < 2 and parts != [name] and parts and match(parts[0]):
        return parts  # "Linalool. *Biologique"에서 덧붙인 말을 뗀 것
    if len(parts) < 2 or not any(map(match, parts)):
        parts = [name]
    return [one for part in parts for one in _joined(part) or [part]]


def _joined(text: str) -> list[str] | None:
    """이름만 이어 적은 글을 나눈다. Limonene Linalool 같은 것이다.

    처음부터 끝까지 아는 이름으로 채워지고, 그렇게 나누는 방법이 하나뿐일 때만 나눈다.
    """
    words = text.split()
    if match(text) or not 1 < len(words) <= LONGEST_LIST:
        return None
    ways: list[list[list[str]]] = [[[]]]  # 낱말 i개까지를 이름으로 채우는 방법
    for end in range(1, len(words) + 1):
        here: list[list[str]] = []
        if BETWEEN.fullmatch(words[end - 1]):
            here += ways[end - 1]
        for start in range(max(0, end - LONGEST_NAME), end):
            if ways[start] and match(name := " ".join(words[start:end])):
                here += [[*way, name] for way in ways[start]]
        ways.append(here[:2])
    if len(ways[-1]) != 1 or any(map(AFFIX.fullmatch, ways[-1][0])):
        return None
    return ways[-1][0]


def _slashed(text: str) -> set[str | None]:
    return {_known(part) for part in re.split(r"[/\\|]", text) if key(part)}


def _apart(text: str) -> list[str]:
    """괄호 안의 "A and B"를 나눈다. 아는 성분이 없으면 설명이거나 한 이름이라 그대로 둔다."""
    parts = [part for part in AND.split(text) if key(part)]
    return parts if not match(text) and any(map(match, parts)) else [text]


def _mentions(text: str, own: str | None) -> bool:
    """나누지 못한 글에 다른 성분의 이름이 들어 있나. "contains Limonene" 같은 것이다."""
    words = re.findall(r"[^\s,;:/&+]+", text)[:40]
    return any(
        (found := _BY_NAME.get(key(" ".join(words[i : i + n])))) and found != own
        for i in range(len(words))
        for n in range(1, 5)
    )


def _uncover(name: str) -> list[str]:
    """괄호 안에 다른 성분이 적혀 있으면 따로 센다. 설명일 뿐이면 그대로 둔다.

    Parfum (Limonene, Linalool)을 향료 하나로 묶으면 리모넨이 없다고 잘못 말하게 된다.
    """
    if _BY_NAME.get(key(name)):
        return [name]
    inside = [
        one
        for text in PARENTHESES.findall(name)
        for part in split(text[1:-1])
        for one in _apart(part.name)
    ]
    own = match(name)
    if set().union(*map(_slashed, inside)) <= {None, own}:
        # 모르는 말이라도 "(dimethicone coated)"처럼 묶음이나 다른 성분의 이름이 들었으면
        # 남긴다. 버리면 그 성분이 없다고 말하게 된다
        return [
            name,
            *(
                i
                for i in inside
                if match(i) != own and (_GROUP_WORDS.search(i) or _mentions(i, own))
            ),
        ]
    return [PARENTHESES.sub(" ", name).strip(), *inside]


def find_term(said: str) -> Term | None:
    """사람이 말한 성분. 같은 이름의 묶음과 성분이 있으면 묶음으로 본다."""
    if said in TERMS:
        return TERMS[said]
    name = _GROUPS_SAID.get(key(said)) or _INGREDIENTS_SAID.get(key(said))
    return TERMS[name] if name else None


def search(said: str, limit: int = 10) -> list[Term]:
    """이름의 일부로 찾는다. 똑같은 이름, 앞이 같은 이름, 들어 있는 이름 순이다."""
    wanted = key(said)
    if not wanted:
        return []

    def rank(term: Term) -> int | None:
        names = [key(name) for name in (term.name, *term.aliases)]
        if wanted in names:
            return 0
        if any(name.startswith(wanted) for name in names):
            return 1
        return 2 if any(wanted in name for name in names) else None

    ranked = [
        (place, term.key not in GROUPS, term.name, term)
        for term in TERMS.values()
        if (place := rank(term)) is not None
    ]
    return [term for *_, term in sorted(ranked, key=lambda row: row[:3])[:limit]]
