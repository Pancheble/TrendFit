"""전성분 글을 성분 이름으로 나눈다. 나눈 이름을 하나로 묶는 것은 names.py가 한다."""

import html
import re
import unicodedata
from typing import NamedTuple

# 라틴 글자로 적은 머리말은 쌍점이 없어도 성분 이름이 아니다
HEADER = re.compile(
    r"^\W*(?:(?:전\s*성분|성분)\s*[:：]"
    r"|(?:(?:in)?active\s+)?(?:ingr[eé]dient(?:es|s|i|e)?|inhaltsstoffe|inci)\b"
    r"(?:\s*/\s*ingr[eé]dient\w*)*\s*[:：]?)\s*",
    re.IGNORECASE,
)
# 성분이 아니라 덧붙인 말. 조각 전체가 이 말일 때만 버린다. "fragrance from natural
# essential oils"처럼 성분이 함께 적힌 것을 버리면 향료가 없는 것처럼 보인다
NOTE = re.compile(
    r"\W*(?:(?:ingr[eé]dients?\s+)?issus? de l.?agriculture biologique"
    r"|(?:ingredients?\s+)?from (?:certified )?organic (?:farming|agriculture)"
    r"|certified organic(?: ingredients?)?|from natural essential oils"
    r"|aus kontrolliert.{0,14}anbau)\W*",
    re.IGNORECASE,
)
# 색만 다른 제품을 한 포장에 적을 때 붙는 말. 뒤의 성분은 들어 있을 수도, 없을 수도 있다
MAY_CONTAIN = re.compile(
    r"\[?\s*(?:\(?\s*\+\s*/\s*-\s*\)?|±|may\s+contain|peut\s+contenir"
    r"|함유\s*가능\s*(?:성분)?)\s*[:：]?",
    re.IGNORECASE,
)
# 1,2-헥산다이올이나 N,N-다이메틸처럼 이름에 든 쉼표에서는 나누지 않는다
SPLIT = re.compile(r"[;•∙●\n]|,(?!(?<=\d,)\d|(?<=\bN,)N\b)")
NANO = re.compile(r"[\[(]\s*nano\s*[\])]", re.IGNORECASE)
# CI 77491/77492/77499처럼 CI를 한 번만 적고 늘어놓은 색소
COLORS = re.compile(r"\bCI\s*\d{5}(?:\s*[/,]\s*\d{5}\b)+", re.IGNORECASE)
# 단위 뒤에 글자가 이어지면 함량이 아니다. PEG-30 Glyceryl의 "30 G"를 지우면 PEG-7과
# PEG-30이 하나로 묶인다
AMOUNT = re.compile(
    r"\(?\s?\d[\d.,]{0,15}\s?(?:%|％|(?:ppm|ppb|mg|g)(?![a-z]))(?:\s?/\s?\w{1,15})?\s?\)?",
    re.IGNORECASE,
)


class Written(NamedTuple):
    name: str
    may_contain: bool


def split(raw: str) -> list[Written]:
    """괄호 안의 쉼표와 1,2-헥산다이올 같은 숫자 사이의 쉼표에서는 나누지 않는다."""
    text = unicodedata.normalize("NFKC", html.unescape(html.unescape(raw)))
    text = re.sub(r"[^\S\n]+", " ", text)
    text = NANO.sub(" ", HEADER.sub("", text))
    if (commas := text.count(",") + text.count(";")) and commas >= text.count("\n"):
        # 쉼표로 나눈 글에서 줄바꿈은 이름 가운데에도 온다
        text = text.replace("\n", " ")
    text = COLORS.sub(
        lambda found: ", ".join(f"CI {n}" for n in re.findall(r"\d{5}", found[0])),
        text,
    )
    # 섞어서 파는 원료를 "A (and) B"로 적은 것
    text = re.sub(r"\(\s*(?:and|&)\s*\)", ", ", text, flags=re.IGNORECASE)
    found: list[Written] = []
    seen_marker = False
    for part_index, part in enumerate(MAY_CONTAIN.split(text)):
        seen_marker = part_index > 0
        for name in _top_level(part):
            name = name.strip().strip("[]*.").strip()
            # 줄표나 함량처럼 이름이 없는 조각은 성분이 아니다
            if key(name) and not NOTE.fullmatch(name):
                found.append(Written(name, seen_marker))
    return found


def _top_level(text: str) -> list[str]:
    """괄호 바깥에서만 나눈다. 닫히지 않은 괄호가 있으면 괄호를 없는 것으로 본다."""
    text = text.replace("[", "(").replace("]", ")")
    if text.count(")") == text.count("(") + 1:  # "[+/- ...]"에서 남은 끝 괄호
        text = re.sub(r"\)(\W*)$", r"\1", text)
    if text.count("(") != text.count(")"):
        return SPLIT.split(text)
    parts, depth, start = [], 0, 0
    for match in re.finditer(rf"[()]|{SPLIT.pattern}", text):
        if match[0] == "(":
            depth += 1
        elif match[0] == ")":
            depth -= 1
        elif depth == 0:
            parts.append(text[start : match.start()])
            start = match.end()
    return [*parts, text[start:]]


def key(name: str) -> str:
    """띄어쓰기, 대소문자, 기호, 함량이 달라도 같은 열쇠가 되게 한다.

    사전에 없는 글자(러시아어, 한자)도 남긴다. 버리면 성분이 없는 것처럼 보인다.
    """
    text = " ".join(unicodedata.normalize("NFKC", name).split())
    text = AMOUNT.sub("", text).casefold()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFC", text))
