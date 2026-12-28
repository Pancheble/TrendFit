"""모은 글에서 새 키워드 후보를 뽑는다. 검색량으로 확인하기 전까지는 후보일 뿐이다."""

import re
from collections import Counter
from collections.abc import Iterable

# ponytail: 형태소 분석기 없이 "꾸미는 말 + 옷·화장품 이름"만 본다. 새 품목 이름 자체는
# 찾지 못한다. 놓치는 것이 많으면 kiwipiepy 같은 분석기를 넣는다
ITEMS = [
    "재킷",
    "자켓",
    "코트",
    "패딩",
    "점퍼",
    "블루종",
    "카디건",
    "가디건",
    "니트",
    "스웨터",
    "후디",
    "맨투맨",
    "셔츠",
    "티셔츠",
    "블라우스",
    "원피스",
    "스커트",
    "팬츠",
    "데님",
    "슬랙스",
    "부츠",
    "로퍼",
    "스니커즈",
    "머플러",
    "틴트",
    "립스틱",
    "블러셔",
    "쿠션",
    "섀도우",
    "세럼",
    "앰플",
    "선크림",
    "마스크팩",
    "레깅스",
    "집업",
    "플리스",
    "무스탕",
    "아이웨어",
    "주얼리",
]
SHORT = ("립", "백", "컷", "펌")  # 한 글자는 붙여 쓴 말 끝에서 찾지 않는다
PLAIN = {
    "이번",
    "올해",
    "올겨울",
    "겨울",
    "여름",
    "가을",
    "신상",
    "신제품",
    "제품",
    "브랜드",
    "아이템",
    "프리미엄",
    "여성",
    "남성",
    "다양",
    "인기",
    "추천",
    "대표",
    "컬렉션",
    "라인",
    "스타일",
    "패션",
    "뷰티",
}
JOSA = re.compile(r"(으로|에서|까지|부터|처럼|을|를|이|가|은|는|의|에|로|와|과|도)$")
# 앞말이 이렇게 끝나면 이름을 꾸미는 말이 아니라 문장의 다른 자리다
NOT_MODIFIER = re.compile(r"(은|는|한|운|던|의|을|를|이|가|에|로|고|며|서|과|와|도)$")
# 해시태그는 "하이넥코트추천"처럼 뒤에 말을 더 붙인다
TAIL = re.compile(r"(추천|코디|스타일링|스타일|룩)+$")
SHORT_MODIFIERS = ("퍼", "롱", "숏", "울")  # 한 글자지만 이름을 꾸미는 말
MIN_POSTS = 2
TOP = 10


def noun(token: str) -> str:
    token = TAIL.sub("", token)
    for word in (token, JOSA.sub("", token)):
        # "겨울코트"처럼 흔한 말만 붙인 것은 새 말이 아니다
        if word in SHORT or any(
            word.endswith(item) and word.removesuffix(item) not in PLAIN
            for item in ITEMS
        ):
            return word
    return ""


def phrases(text: str) -> set[str]:
    found = set()
    # 쉼표나 마침표 너머의 말은 잇지 않는다
    for part in re.split(r"[^\w\s]|\n", text):
        before = ""
        for token in part.split():
            word = noun(token)
            if word and word not in ITEMS and word not in SHORT:
                found.add(word)  # 붙여 쓴 말: 퍼재킷
            elif (
                word
                and (len(before) >= 2 or before in SHORT_MODIFIERS)
                and not before.isdigit()
                and before not in PLAIN
                and not NOT_MODIFIER.search(before)
            ):
                found.add(f"{before} {word}")
            before = token
    return found


def candidates(
    posts: Iterable[tuple[str, Iterable[str]]], known: Iterable[str]
) -> list[str]:
    """(본문, 해시태그)들에서 두 글 이상에 나온 말. 많이 나온 것부터이고 아는 말은 뺀다.

    띄어쓰기만 다르면 같은 말이다.
    """
    counts: Counter[str] = Counter()
    names: dict[str, str] = {}
    for body, tags in posts:
        found = phrases(body).union(*(phrases(tag) for tag in tags))
        keys: dict[str, str] = {}
        for phrase in sorted(found):
            keys.setdefault(phrase.replace(" ", ""), phrase)
        for key, phrase in keys.items():
            names.setdefault(key, phrase)
            counts[key] += 1
    skip = {word.replace(" ", "") for word in known}
    ranked = sorted(counts, key=lambda key: (-counts[key], key))
    return [names[k] for k in ranked if counts[k] >= MIN_POSTS and k not in skip][:TOP]
