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
from app.cosmetics.parse import key, split

PARENTHESES = re.compile(r"\([^()]*\)")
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
        number: Ingredient(number, number, tuple(aliases))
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


def match(name: str) -> str | None:
    """성분 이름 하나를 INCI 이름으로 바꾼다. 확실하지 않으면 None이다."""
    if found := _BY_NAME.get(key(name)):
        return found
    # Aqua/Water/Eau처럼 늘어놓은 이름은 모두 같은 성분일 때만 받는다
    same = _slashed(PARENTHESES.sub(" ", name))
    if len(same) == 1 and (found := same.pop()):
        return found
    # CI 17200 / RED 33처럼 번호에 색 이름이 붙은 것
    numbers = set(COLOR_NUMBER.findall(name))
    if len(numbers) != 1 or not COLOR_WORDS.fullmatch(COLOR_NUMBER.sub("", name)):
        return None
    number = f"CI {numbers.pop()}"
    found = _BY_NAME.get(key(number), number)
    # CI 42090 (Blue 2)처럼 번호와 색 이름이 서로 다르면 어느 쪽인지 알 수 없다
    said = {_BY_NAME.get(key(part)) for part in re.split(r"[/()]", name)}
    return found if said <= {None, found} else None


def read(raw: str) -> list[Read]:
    """전성분 글을 나누고 저마다 이름을 묶는다."""
    found = []
    for name, may_contain in split(raw):
        for part in _uncover(name):
            if key(part):  # "(Linalool, Limonene)"처럼 괄호 앞에 이름이 없는 것
                found.append(Read(part, match(part), may_contain))
    return found


def _slashed(text: str) -> set[str | None]:
    return {_BY_NAME.get(key(part)) for part in re.split(r"[/\\|]", text) if key(part)}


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
