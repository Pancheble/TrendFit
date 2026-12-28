"""화면에 보일 추천 문장. 전성분에 있고 없는 것과 순서를 정한 까닭만 말한다.

효능을 보장하거나 치료를 뜻하는 말, 전문가가 권했다는 말은 화장품 광고에서 쓸 수 없다
(화장품법 제13조, 시행규칙 별표 5). "없다"도 시험 자료가 있어야 하는 주장이라 쓰지 않고,
등록된 전성분에서 찾지 못했다고만 한다. 문장은 여기서만 만들고 `forbidden`으로 시험한다.

`forbidden`은 식약처 「화장품 표시·광고 관리 지침」(2026-11-30)의 예를 옮긴 것이다. 걸리지
않았다고 써도 된다는 뜻은 아니다. LLM이 쓴 문장(#66)은 내보내기 전에 꼭 거른다.

논문은 papers.py의 것만 보여 준다. 그 문장도 `forbidden`으로 시험하고, 논문 제목만 원문
그대로 둔다.
"""

import re
from collections.abc import Sequence

from app.contract import SkinType
from app.cosmetics.names import Term, shown
from app.cosmetics.papers import Outcome

SKIN_NAMES = {
    SkinType.DRY: "건성",
    SkinType.OILY: "지성",
    SkinType.COMBINATION: "복합성",
    SkinType.SENSITIVE: "민감성",
}


OUTCOMES = {
    Outcome.NONE: "차이를 찾지 못했어요",
    Outcome.MIXED: "결과가 엇갈렸어요",
    Outcome.DIFFERENCE: "차이가 있었어요",
    Outcome.RATE: "반응한 비율을 셌어요",
}
OTHER_PRODUCT = (
    "이 상품으로 한 연구가 아니에요. 연구에 쓴 농도나 제형은 이 상품과 다를 수 있어요."
)


def with_particle(word: str, after_consonant: str, after_vowel: str) -> str:
    """받침에 맞는 조사를 붙인다. 영어 낱말로 끝나면 읽는 법이 갈려 둘 다 적는다."""
    if word[-1].isascii() and word[-1].islower():
        return f"{word}{after_consonant}({after_vowel})"
    last = ord(word[-1]) - ord("가")
    closed = 0 <= last < 11172 and last % 28 != 0
    return word + (after_consonant if closed else after_vowel)


def present(term: Term, listed: Sequence[str]) -> str:
    names = ", ".join(shown(name) for name in listed)
    said = f"등록된 전성분에 {with_particle(term.name, '이', '가')} 있어요"
    return said if names == term.name else f"{said}: {names}"


def absent(term: Term) -> str:
    name = with_particle(term.name, "을", "를")
    return f"등록된 전성분에서 {name} 찾지 못했어요"


def ordered(skin_type: SkinType, terms: Sequence[Term], place: str) -> str:
    names = ", ".join(term.name for term in terms)
    skin = with_particle(SKIN_NAMES[skin_type], "을", "를")
    return f"{skin} 골라 {place}에 뒀어요: {names}"


def no_research(term: Term) -> str:
    return f"확인해 둔 논문 가운데 {term.name} 연구가 없어요"


def other_ingredient(tested: Sequence[str], listed: Sequence[str]) -> str:
    """같은 묶음이지만 연구에 쓴 성분과 상품에 든 성분이 다를 때."""
    used, has = (", ".join(map(shown, names)) for names in (tested, listed))
    return f"연구에 쓴 성분: {used}. 이 상품에 적힌 성분: {has}"


# 빈칸은 띄어 써도, 붙여 써도 걸린다. 빈칸이 없는 말은 붙여 쓴 것만 걸려서, "조건 선택"의
# "건선"처럼 두 낱말에 걸친 것은 막지 않는다. 조금 넓게 막고, 막히면 문장을 다시 쓴다.
_FORBIDDEN = (
    # 병을 고치거나 막는다는 말
    "치료|완치|예방|치유|회복|개선|완화|도움|도와|명현 현상|항암",
    "아토피|건선|습진|피부염|무좀|백선|여드름|뾰루지|비염|질염|헤르페스|사마귀|쥐젖",
    "상처|흉터|반흔|홍조|홍반|가려움|소양증|통증|진통|찰과상|화상|발진|모낭충",
    # 의약품이나 시술로 알게 하는 말
    "염증|항염|소염|항균|살균|소독|항바이러스|항진균|항알레르기|진정(?!한)",
    "재생|면역|해독|디톡스|독소|노폐물|혈액 순환|혈행|호르몬|항산화",
    "세포|콜라겐|유전자|DNA|줄기 세포|엑소좀|리포좀|배양액|진피",
    "셀룰라이트|지방|체중|다이어트|탈모|발모|육모|이중턱|중안부|튼살|임신선",
    "근육|피로|메디슨|드럭|메디컬|코스메슈티컬|보톡스|필러|레이저|의료|마이크로니들",
    "의사|약사|전문의|전문가|피부과|병원|약국",
    # 심사받지 않은 기능이나 효능을 말하는 것
    "효과|효능|기능성|고시 성분|촉진|강화|에 좋|에게 좋",
    "미백|화이트닝|기미|주근깨|잡티|검버섯|주름|링클|노화|안티 에이징|피부 나이",
    r"자외선|\bUV\b|\bUV[AB]|\bSPF|다크 서클|붓기|피부 장벽|피부 깊숙|즉각|즉시|최고|최상",
    # 안전하다는 말과 확인하지 않은 무첨가
    "부작용|안전|무해|무자극|저자극|천연|유기농|EWG|식약처|인증",
    "無|무첨가|미함유|프리(?!미엄|지아|즈|뷰)|free(?!sia|ze)",
    "무(파라벤|알코올|알콜|향|오일|보존제|방부제|스테로이드|실리콘|설페이트|색소)",
    r"무(벤조피렌|수은)|detox|wrinkle|whitening|anti.?aging|stem cell|acne|eczema",
    r"\b(cures?|heals?|healing|heal)\b",
)
FORBIDDEN = tuple(
    re.compile(pattern.replace(" ", r"\s*"), re.IGNORECASE) for pattern in _FORBIDDEN
)


def forbidden(text: str) -> list[str]:
    """쓰면 안 되는 말을 찾는다. 빈 목록이면 걸린 것이 없다."""
    return [found[0] for pattern in FORBIDDEN for found in pattern.finditer(text)]
