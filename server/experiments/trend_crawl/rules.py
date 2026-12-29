"""trend-keyword-rules.md의 추출 규칙. `python -m experiments.trend_crawl.rules`로 사례를 확인한다."""

import re
from typing import TypedDict

from app.trend.collect import URL

ITEMS: dict[str, str] = {
    "아우터": "패딩 베스트|패딩|코트|재킷|자켓|무스탕|점퍼|블루종|집업|야상|파카",
    "상의": "가디건|카디건|니트|스웨터|셔츠|티셔츠|블라우스|맨투맨|후드티|후디|플리스|베스트|조끼|터틀넥",
    "하의": "데님|청바지|슬랙스|팬츠|바지|스커트|치마|레깅스",
    "원피스": "원피스|드레스",
    "신발": "스니커즈|운동화|로퍼|부츠|힐|플랫슈즈|메리제인|샌들|슬리퍼|구두",
    "가방": "숄더백|토트백|크로스백|백팩|호보백|가방",
    "모자": "비니|볼캡|버킷햇|바라클라바|모자",
    "기타 액세서리": "머플러|목도리|스카프|니삭스|삭스|양말|장갑|벨트|주얼리|귀걸이|목걸이|안경|선글라스|타이즈|스타킹",
    "립": "틴트|립스틱|립글로스|립밤|오버립|립",
    "메이크업": "블러셔|섀도우|쿠션|아이라인|아이라이너|마스카라|하이라이터|파운데이션",
    "스킨케어": "세럼|수분크림|선크림|앰플|크림|토너|마스크팩",
    "헤어스타일": "단발|레이어드컷|허쉬컷|히메컷|보브컷|펌|염색|앞머리|포니테일|번헤어",
    "헤어케어": "샴푸|트리트먼트|헤어오일|헤어에센스",
}
CATEGORY = {word: cat for cat, words in ITEMS.items() for word in words.split("|")}
CARE = {"스킨케어", "헤어케어"}
BEAUTY = {"립", "메이크업", "헤어스타일"}

COLORS = (
    "블랙|화이트|아이보리|크림|베이지|브라운|카키|그레이|차콜|네이비|블루|스카이블루|"
    "레드|버건디|핑크|옐로우|그린|민트|퍼플|라벤더|실버|골드|누드|코랄|말린장미|애쉬|"
    "검정|흰|회색|갈색|남색|빨간|분홍|초록"
)
DETAILS = (
    "오버핏|와이드|슬림|크롭|루즈|세미|스트레이트|부츠컷|조거|카고|플리츠|머메이드|"
    "A라인|H라인|하이웨이스트|로우라이즈|로우 프로파일|슬라우치|미니|미디|맥시|롱|숏|하프|"
    "퍼카라|퍼|울|니트|가죽|레더|스웨이드|데님|코듀로이|벨벳|트위드|캐시미어|알파카|"
    "플리스|패딩|경량|구스|버튼넥|브이넥|라운드넥|터틀넥|하이넥|카라|후드|떡볶이|더블|싱글|"
    "케이블|꽈배기|골지|체크|스트라이프|도트|레오파드|아가일|노르딕|글로시|매트|촉촉|"
    "셔츠|레이어드|무지|펀칭|시스루|새틴|레이스|털|청"
)
CONTEXT_WORDS = "남자|여자|남성|여성"
MODIFIERS = sorted(
    set(f"{COLORS}|{DETAILS}|{CONTEXT_WORDS}".split("|")), key=len, reverse=True
)
ITEM_RE = re.compile(
    r"(?<![가-힣A-Za-z])"
    rf"(?P<mods>(?:(?:{'|'.join(MODIFIERS)})\s?)*)"
    rf"(?P<item>{'|'.join(sorted(CATEGORY, key=len, reverse=True))})"
)
# 한 글자 품목은 뒤에 다른 말이 붙으면 품목이 아니다(립스틱은 따로 있다)
SHORT_TAIL = re.compile(r"(?![가-힣])|(?=[은는이가을를도과와에엔로]|메이크업|컬러)")

STYLES = {
    "그래놀라 코어": "그래놀라\\s?코어|granola\\s?core",
    "발레코어": "발레\\s?코어",
    "고프코어": "고프\\s?코어|gorp\\s?core",
    "올드머니룩": "올드\\s?머니",
    "꾸안꾸": "꾸안꾸",
    "놈코어": "놈코어",
    "보헤미안": "보헤미안|보호\\s?시크",
    "프레피룩": "프레피",
    "Y2K": "y2k",
    "빈티지룩": "빈티지\\s?룩",
    "미니멀룩": "미니멀\\s?룩",
    "스트릿룩": "스트릿\\s?(룩|패션|코디)",
    "시티보이룩": "시티\\s?보이",
    "아메카지": "아메카지",
    "긱시크": "긱\\s?시크",
    "슬라빅 메이크업": "슬라빅|slavic\\s?make\\s?up|러시아\\s?메이크업",
    "미소녀 메이크업": "미소녀\\s?메이크업",
    "글로우 메이크업": "글로우\\s?메이크업|물광\\s?메이크업",
    "숙취 메이크업": "숙취\\s?메이크업",
    "음영 메이크업": "음영\\s?메이크업",
    "도자기 피부 표현": "도자기\\s?피부",
}
SITUATIONS = "출근룩|하객룩|데이트룩|면접룩|등교룩|개강룩|여행룩|공항패션|연말룩|결혼식"
SALES = re.compile(
    r"구매\s?링크|공구|공동구매|판매\s?방송|라이브\s?특가|쿠폰|할인\s?코드"
)
PRICE = re.compile(r"\d{1,3}(?:,\d{3})+\s?원|₩\s?\d")
FUTURE = re.compile(
    r"(?<!2026-)(?<!2026/)(?<!26/)(?:20)?(?:2[7-9])\s?(?:S/?S|F/?W|A/?W|봄|여름)|(?:S/?S|F/?W)\s?20?2[7-9]|2027[^\n]{0,15}(?:전망|트렌드|컬렉션|패션)",
    re.IGNORECASE,
)
CHOICE = re.compile(
    r"원픽|\bvs\b|VS|아니면|둘\s?중|중\s?(?:에서?\s)?(?:뭐|어떤|당신|골라)"
)
LINK = re.compile(
    r"안에|위에|위로|아래에|밑에|레이어드|매치|함께|같이|곁들|\+|(?:에는|엔|에)\s|"
    r"(?:입고|신고|두르고|걸치고|메고|들고)"
)
LOOK = re.compile(r"(?i)\blook\s?\d+|\d+\s?번\s?룩|\bootd\s?\d+")


class Item(TypedDict):
    category: str
    name: str


class Outfit(TypedDict):
    items: list[str]
    relation: str  # "안: X / 밖: Y" 또는 ""
    evidence: str


class Extracted(TypedDict):
    excluded: str  # 광고, 미래 시즌, 또는 ""
    items: list[Item]
    styles: list[str]
    outfits: list[Outfit]
    situations: list[str]
    gender: list[str]
    review: list[str]  # 처음 보는 꾸밈말과 앞뒤 문장


def canon(text: str) -> str:
    return text.replace("자켓", "재킷").replace("카디건", "가디건")


def colorless(name: str) -> str:
    """블루 니트 → 니트. 색만 빼고 핏·기장은 남긴다."""
    return re.sub(rf"(?<![가-힣])(?:{COLORS})\s?(?=[가-힣A-Z])", "", name)


def same(name: str) -> str:
    """띄어쓰기만 다르면 같은 말이다."""
    return canon(name).replace(" ", "")


# 품목 글자로 시작하지만 다른 말인 것
NOT_ITEM = {
    "쿠션": "화|감|\\s?창",
    "힐": "\\s?(?:컵|패드)",
    "베스트": "셀러|\\s?셀러|\\s?아이템",
    "드레스": "업|룸|\\s?코드",
    "크림": "\\s?(?:톤|컬러|색|빛)",
}
# 대신하거나 빼고 입는 옷은 함께 입은 것이 아니다
NOT_WORN = re.compile(
    rf"(?:{'|'.join(sorted(CATEGORY, key=len, reverse=True))})\s?(?:대신|없이)"
)
# 고르는 말이나 상품 나열은 착장이 아니다
LISTING = re.compile(
    r"부터|\s등\s|선보|출시|라인업|제품군|(?:니트|셔츠|코트|재킷|팬츠|데님|스커트)(?:이)?나\s"
)


def find_items(text: str) -> list[tuple[Item, int, str]]:
    """(품목, 위치, 앞의 낯선 말)."""
    found: list[tuple[Item, int, str]] = []
    for match in ITEM_RE.finditer(text):
        word = match["item"]
        if len(word) == 1 and not SHORT_TAIL.match(text, match.end()):
            continue
        if word in NOT_ITEM and re.match(NOT_ITEM[word], text[match.end() :]):
            continue
        mods = match["mods"]
        for gendered in CONTEXT_WORDS.split("|"):
            mods = mods.replace(gendered, "")
        name = canon(" ".join((mods + word).split()))
        before = re.search(r"([가-힣A-Za-z]+)\s$", text[: match.start()])
        unknown = before[1] if before and not mods.strip() else ""
        found.append(
            ({"category": CATEGORY[word], "name": name}, match.start(), unknown)
        )
    return found


def tag_item(tag: str) -> Item | None:
    """#퍼자켓코디 → 퍼 재킷. #겨울코디처럼 품목이 아니면 None."""
    bare = re.sub(r"(추천|코디|스타일링)+$", "", tag)
    match = ITEM_RE.fullmatch(bare)
    if not match:
        return None
    return find_items(bare)[0][0] if find_items(bare) else None


def relation(clause: str, hits: list[tuple[Item, int, str]]) -> str:
    for word, inner_first in (("안에", False), ("위에", True), ("위로", True)):
        at = clause.find(word)
        if at < 0:
            continue
        left = [h[0]["name"] for h in hits if h[1] < at]
        right = [h[0]["name"] for h in hits if h[1] > at]
        if left and right:
            inner, outer = (left[-1], right[0]) if inner_first else (right[0], left[-1])
            return f"안: {inner} / 밖: {outer}"
    return ""


def outfits(body: str) -> list[Outfit]:
    found: dict[tuple[str, ...], Outfit] = {}
    plain = re.sub(r"#\S+", " ", body)  # 해시태그 나열은 조합이 아니다
    for sentence in re.split(
        r"[.!?。\n♡♥✔✅|/]+|" + LOOK.pattern.removeprefix("(?i)"), plain
    ):
        if not sentence or CHOICE.search(sentence) or LISTING.search(sentence):
            continue
        parts = sentence.split(",")
        linked = [p for p in parts if LINK.search(p) and len(find_items(p)) >= 2]
        # "A엔 B, C엔 D"는 두 조합이다. 그렇지 않으면 쉼표는 경계가 아니다
        clauses = linked if len(linked) >= 2 else [sentence]
        for clause in clauses:
            clause = NOT_WORN.sub(" ", clause)
            hits = [
                h for h in find_items(clause) if h[0]["category"] not in CARE | BEAUTY
            ]
            names = list(dict.fromkeys(h[0]["name"] for h in hits))
            names = [
                n for n in names if not any(o != n and o.endswith(n) for o in names)
            ]
            if len(names) < 2 or not LINK.search(clause):
                continue
            key = tuple(sorted(same(n) for n in names))
            found.setdefault(
                key,
                {
                    "items": names,
                    "relation": relation(clause, hits),
                    "evidence": " ".join(clause.split())[:200],
                },
            )
    return list(found.values())


def excluded(title: str, text: str) -> str:
    if FUTURE.search(title or text) and "지금" not in text:
        return "미래 시즌"
    return ""


def extract(title: str, body: str) -> Extracted:
    # 광고·구매 링크 글도 집계한다(2026-12-29 사용자 결정). 주소만 지운다
    body = URL.sub(" ", body)
    text = f"{title}\n{body}"
    result: Extracted = {
        "excluded": excluded(title, text),
        "items": [],
        "styles": [],
        "outfits": [],
        "situations": [],
        "gender": [],
        "review": [],
    }
    if result["excluded"]:
        return result
    items: dict[str, Item] = {}
    for item, at, unknown in find_items(re.sub(r"#\S+", " ", text)):
        items.setdefault(same(item["name"]), item)
        if unknown:
            result["review"].append(f"{unknown} {item['name']}")
    for tag in re.findall(r"#(\w+)", text):
        if tagged := tag_item(tag):
            items.setdefault(same(tagged["name"]), tagged)
    result["items"] = list(items.values())
    result["styles"] = [
        n for n, p in STYLES.items() if re.search(p, text, re.IGNORECASE)
    ]
    result["outfits"] = outfits(f"{title}\n{body}")
    result["situations"] = sorted(set(re.findall(SITUATIONS, text)))
    result["gender"] = sorted(
        {"남성" if w[0] == "남" else "여성" for w in re.findall(CONTEXT_WORDS, text)}
    )
    result["review"] = list(dict.fromkeys(result["review"]))
    return result


def check() -> None:
    """규칙 문서 7절의 기대 결과."""

    def names(text: str) -> set[str]:
        return {i["name"] for i in extract("", text)["items"]}

    def combos(text: str) -> list[set[str]]:
        return [set(o["items"]) for o in extract("", text)["outfits"]]

    assert names("미친 니트, 갖춘 니트, 바꾼 립") == {"니트", "립"}
    male = extract("", "남자친구야, 니트 입을 땐 이렇게 입어줘 #남자니트코디")
    assert (
        names("#남자니트코디") == {"니트"}
        and male["gender"] == ["남성"]
        and not male["outfits"]
    )
    two = extract("", "숏패딩 안에 블루 니트 하나, 플리스 위에 패딩 베스트 하나")[
        "outfits"
    ]
    assert [o["relation"] for o in two] == [
        "안: 블루 니트 / 밖: 숏패딩",
        "안: 플리스 / 밖: 패딩 베스트",
    ], two
    assert combos("숏팬츠엔 슬라우치 롱부츠, 스커트엔 니삭스+로퍼처럼") == [
        {"숏팬츠", "슬라우치 롱부츠"},
        {"스커트", "니삭스", "로퍼"},
    ]
    assert names("아이보리·베이지·그레이 중 원픽은? #퍼카라니트") == {"퍼카라니트"}
    assert extract("", "#slavicmakeup #러시아메이크업")["styles"] == ["슬라빅 메이크업"]
    shoe = extract(
        "", "아이유가 신은 새해 운동화, 뉴발란스 204L · 로우 프로파일 스니커즈"
    )
    assert (
        "로우 프로파일 스니커즈" in {i["name"] for i in shoe["items"]}
        and not shoe["outfits"]
    )
    assert extract("28 S/S Women's Style Forecast", "")["excluded"] == "미래 시즌"
    assert not extract("2027 남성 트렌드", "지금 바로 즐기기 좋은")["excluded"]
    assert (
        names("#퍼자켓코디 퍼 재킷") <= {"퍼재킷", "퍼 재킷"}
        and len(names("#퍼자켓코디 퍼 재킷")) == 1
    )
    assert names("니트 가디건 #니트가디건") == {"니트 가디건"}
    assert names("부츠컷 팬츠와 롱부츠") == {"부츠컷 팬츠", "롱부츠"}
    assert names("#겨울코디 유니트 스코트랜드 립스틱") == {"립스틱"}
    assert not names("베스트셀러 컬러, 연말 드레스업, 크림 톤")
    assert not combos("패딩 대신 코트를 함께")
    assert not combos("니트, 가디건, 코트, 무스탕 등 겨울옷에 매치")
    assert combos("롱 코트에 데님, 코트와 함께") == [{"롱 코트", "데님"}]
    assert not extract("체크는 겹쳐 입으세요", "Moschino 2027 S/S")["excluded"]
    assert not extract("2026-2027 가을/겨울 홀리데이", "")["excluded"]
    ad = extract(
        "", "[광고] 블랙 코트 구매 링크 https://shop.test/coat-니트 39,000원 49,000원"
    )
    assert not ad["excluded"] and [i["name"] for i in ad["items"]] == ["블랙 코트"]
    assert not names("쿠션화의 뒤꿈치를 감싸는 힐 컵")
    print("규칙 사례 통과")


if __name__ == "__main__":
    check()
