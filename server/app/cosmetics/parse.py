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
# 글 가운데에 다시 나오는 머리말. 쌍점이 있을 때만 머리말로 본다. 여러 나라 말로 늘어놓은
# INGREDIENTS/SASTOJCI/СЪСТАВКИ:도 머리말만 지우고, 앞뒤에 적힌 말은 남긴다
HEADER_WORDS = (
    r"(?:(?:in|other )?(?:in)?active |other |autres )?ingr[eé]d[ií]?en[a-zéë]{1,4}"
    r"|inhaltsstoffe|inci|sastojci|sestavine|zloženie|složení|składniki|composition"
    r"|состав|съставки|coctab"
)
HEADER_INSIDE = re.compile(
    rf"(?<!\w)/?(?:{HEADER_WORDS})(?!\w)(?:\s?[/(]\s?(?:{HEADER_WORDS})(?!\w)\)?)*\s?[:：]",
    re.IGNORECASE,
)
# 회사가 붙인 처방 번호. (F.I.L. C159447/2)와, 머리말 앞의 1165932 B. 색소 번호는 다섯
# 자리라서 여섯 자리부터 본다
FORMULA = re.compile(
    r"\(?\s*(?:\bcode\s*)?\bF\s?\.?\s?I\s?\.?\s?L\b\s?\.?\s*:?\s*[A-Z]?\s?\d{4,9}"
    r"\s*/\s*\d{1,2}\b\s*\)?",
    re.IGNORECASE,
)
# CI 42090을 142090, 042090, C142090으로 잘못 읽은 것은 남긴다. 여섯 자리는 뒤에 끝 번호가 더
# 있거나 다른 글자로 시작할 때만 처방 번호로 본다
CODE = re.compile(
    r"\W*(?:[1-9]\d{6,7}(?:\s*[A-Z]?\d{0,3})?|[2-9]\d{5}\s+\d{1,3}|[ABD-Z]\d{6,8}"
    r"|[A-Z]\d{5,8}/\d{1,2}|FIL[ .]?\d{4}[.\dV]*)\W*|\([A-Z]\d\d\)"
)
# 성분 목록 끝에 붙는 안내. 문장이 정해져 있어 통째로 뺀다
NOTICE = re.compile(
    r"please be aware that ingredient lists for the products of our brand are updated"
    r" regularly\.?\s*please refer to the ingredient list on your product package for the"
    r" most up to date list of ingredients to ensure it is suitable to your personal use"
    r"|\b\d[\d.,]{0,6} ?% du total (?:des ingrédients )?(?:est|sont) (?:d.origine naturelle"
    r"|issus de l.agriculture biologique)",
    re.IGNORECASE,
)
# 각주 번호. 그대로 두면 Parfum²가 Parfum2가 된다
FOOTNOTE_NUMBER = re.compile(r"[¹²³⁴⁵]")
# 성분이 아니라 덧붙인 말. 조각 전체가 이 말일 때만 버린다. "fragrance from natural
# essential oils"처럼 성분이 함께 적힌 것을 버리면 향료가 없는 것처럼 보인다
NOTE = re.compile(
    r"\W*(?:(?:ingr[eé]dients?\s+)?issus? de l.?agriculture biologique"
    r"|(?:natural\s+)?(?:ingredients?\s+)?from (?:certified |controlled |natural )?"
    r"organic (?:farming|agriculture|cultivation)"
    r"|issued from organic agriculture|biologi(?:que|co)|organik tarım içeriği"
    r"|certified organic(?: ingredients?)?|organic(?: ingredients?)?|plant derived"
    r"|derived from (?:coconut|vegetable) oil|not tested on animals"
    r"|ingredienti da agricoltura biologica(?: controllata)?"
    r"|(?:from|fatto con|de|da) (?:natural )?essential oils"
    r"|natural(?:ly)? (?:constituents?|components?|occurring|found|present)"
    r" (?:of|in) (?:the )?essential oils(?: listed)?"
    r"|(?:(?:inhaltsstoffe|zutaten|rohstoffe)\s+)?aus kontrolliert.{0,14}anbau"
    r"|(?:ingr[eé]dients?\s+)?issus? de l.?agriculture biologique\s*/\W*"
    r"ingredients? from organic farming)\W*",
    re.IGNORECASE,
)
# 색만 다른 제품을 한 포장에 적을 때 붙는 말. 뒤의 성분은 들어 있을 수도, 없을 수도 있다
MAY_CONTAIN = re.compile(
    r"\[?\s*(?:\(?\s*\+\s*/\s*-\s*\)?|±|may\s+contain|peut\s+contenir"
    r"|함유\s*가능\s*(?:성분)?)\s*[:：]?",
    re.IGNORECASE,
)
# 1,2-헥산다이올이나 N,N-다이메틸처럼 이름에 든 쉼표에서는 나누지 않는다. "1, 2-헥산다이올"도
# 같다
SPLIT = re.compile(r"[;•∙●\n]|,(?!(?<=\d,)\d|(?<=\b1,) 2-|(?<=\bN,)N\b)")
NANO = re.compile(r"[\[(]\s*nano\s*[\])]", re.IGNORECASE)
# CI 77491/77492/77499처럼 CI를 한 번만 적고 늘어놓은 색소
COLORS = re.compile(r"\bCI\s*\d{5}(?:\s*[/,]\s*\d{5}\b)+", re.IGNORECASE)
# 단위 뒤에 글자가 이어지면 함량이 아니다. PEG-30 Glyceryl의 "30 G"를 지우면 PEG-7과
# PEG-30이 하나로 묶인다
AMOUNT = re.compile(
    r"\(?\s?\d[\d.,]{0,15}\s?(?:%|％|(?:ppm|ppb|mg|g)(?![a-z]))(?:\s?/\s?\w{1,15}|\s?[wv]/[wv]\b)?\s?\)?",
    re.IGNORECASE,
)


class Written(NamedTuple):
    name: str
    may_contain: bool


def split(raw: str) -> list[Written]:
    """괄호 안의 쉼표와 1,2-헥산다이올 같은 숫자 사이의 쉼표에서는 나누지 않는다."""
    text = FOOTNOTE_NUMBER.sub(" ", html.unescape(html.unescape(raw)))
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[^\S\n]+", " ", text)
    text = HEADER.sub("", text)
    commas, lines = text.count(",") + text.count(";"), text.count("\n")
    for aside_text in (NOTICE, HEADER_INSIDE, FORMULA):
        text = aside_text.sub(" , ", text)
    text = NANO.sub(" ", text)
    if commas and commas >= lines:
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
        for name in outside(part, SPLIT):
            name = name.strip().strip("[]*.").strip()
            # 줄표나 함량처럼 이름이 없는 조각은 성분이 아니다
            if key(name) and not aside(name):
                found.append(Written(name, seen_marker))
    return found


def aside(name: str) -> bool:
    """성분이 아니라 덧붙인 말이나 번호."""
    return bool(NOTE.fullmatch(name) or CODE.fullmatch(name))


def outside(text: str, split_at: re.Pattern[str]) -> list[str]:
    """괄호 바깥에서만 나눈다. 닫히지 않은 괄호가 있으면 괄호를 없는 것으로 본다."""
    text = text.replace("[", "(").replace("]", ")")
    if text.count(")") == text.count("(") + 1:  # "[+/- ...]"에서 남은 끝 괄호
        text = re.sub(r"\)(\W*)$", r"\1", text)
    if text.count("(") != text.count(")"):
        return split_at.split(text)
    parts, depth, start = [], 0, 0
    for match in re.finditer(rf"[()]|{split_at.pattern}", text):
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
