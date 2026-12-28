"""코디를 고치는 말 알아듣기. DB 없이 본다. 틀리게 바꾸는 것이 못 알아듣는 것보다 나쁘다."""

from typing import Any

import pytest

from app.contract import Category, ColorName
from app.outfit.listen import Heard, Kind, Rest, Want, understand

OUTER, TOP, BOTTOM, SHOES, LIP = (
    Category.OUTER,
    Category.TOP,
    Category.BOTTOM,
    Category.SHOES,
    Category.LIP,
)
SKIRT = Want(part=BOTTOM, kind=Kind.SKIRT)
FROM_JEANS = Want(part=BOTTOM, kind=Kind.SKIRT, was=Kind.JEANS)
FROM_PANTS = Want(part=BOTTOM, kind=Kind.SKIRT, was=Kind.PANTS)
NEW_SHOES = Want(part=SHOES)


def keep(*parts: Category) -> Heard:
    return Heard(keep=frozenset(parts))


def swap(*wants: Want, **others: Any) -> Heard:
    return Heard(swaps=wants)._replace(**others)


KEEP_JACKET = {"keep": frozenset({OUTER})}


@pytest.mark.parametrize(
    ("said", "heard"),
    [
        # 이슈와 문서의 말
        ("재킷은 그대로, 청바지 대신 치마로", swap(FROM_JEANS, **KEEP_JACKET)),
        ("이 재킷은 그대로, 청바지 대신 치마로", swap(FROM_JEANS, **KEEP_JACKET)),
        ("재킷은그대로청바지대신치마로", swap(FROM_JEANS, **KEEP_JACKET)),
        ("재킷은 그대로 두고 바지를 치마로 바꿔 줘.", swap(FROM_PANTS, **KEEP_JACKET)),
        # 무엇으로 바꿀지
        ("치마로", swap(SKIRT)),
        ("치마로 바꿔 줄래?", swap(SKIRT)),
        ("치마로 해 주세요", swap(SKIRT)),
        ("바지 말고 치마로 하고 재킷은 그대로 둬", swap(FROM_PANTS, **KEEP_JACKET)),
        ("바지 말고 치마 보여 줘", swap(FROM_PANTS)),
        (
            "치마 말고 바지로 바꿔 줘",
            swap(Want(part=BOTTOM, kind=Kind.PANTS, was=Kind.SKIRT)),
        ),
        ("미니스커트로 바꾸고 싶어", swap(Want(part=BOTTOM, kind=Kind.MINI_SKIRT))),
        ("티셔츠를 셔츠로", swap(Want(part=TOP, kind=Kind.SHIRT, was=Kind.TSHIRT))),
        ("립스틱 말고 틴트로", swap(Want(part=LIP, kind=Kind.TINT, was=Kind.LIPSTICK))),
        (
            "검은 치마로 바꿔 줘",
            swap(Want(part=BOTTOM, kind=Kind.SKIRT, color=ColorName.BLACK)),
        ),
        ("신발은 흰색으로", swap(Want(part=SHOES, color=ColorName.WHITE))),
        ("신발은 흰 걸로 바꿔 줘", swap(Want(part=SHOES, color=ColorName.WHITE))),
        (
            "치마는 빨간색으로 바꿔 줘",
            swap(Want(part=BOTTOM, kind=Kind.SKIRT, color=ColorName.RED)),
        ),
        # 무엇을 바꿀지만 말했다
        ("신발 바꿔 줘", swap(NEW_SHOES)),
        ("신발만 바꿔 줘", swap(NEW_SHOES)),
        ("신발은 다른 걸로", swap(NEW_SHOES)),
        ("다른 신발로 바꿔 줘", swap(NEW_SHOES)),
        ("청바지 바꿔 줘", swap(Want(part=BOTTOM, was=Kind.JEANS))),
        ("치마 말고 다른 걸로", swap(Want(part=BOTTOM, without=Kind.SKIRT))),
        ("재킷 말고 신발 바꿔 줘", swap(NEW_SHOES)),
        ("상의랑 신발 바꿔 줘", swap(Want(part=TOP), NEW_SHOES)),
        (
            "셔츠를 니트로, 바지를 치마로",
            swap(Want(part=TOP, kind=Kind.KNIT, was=Kind.SHIRT), FROM_PANTS),
        ),
        # 바꾸지 말라는 말
        ("재킷은 바꾸지 마", keep(OUTER)),
        ("재킷은 바꾸지 말고 치마로 바꿔 줘", swap(SKIRT, **KEEP_JACKET)),
        ("재킷 안 바꿀래", keep(OUTER)),
        ("재킷은 안 바꿔도 돼", keep(OUTER)),
        ("재킷은 바꾸면 안 돼", keep(OUTER)),
        ("재킷은 바꾸고 싶지 않아", keep(OUTER)),
        ("재킷, 신발은 그대로", keep(OUTER, SHOES)),
        ("재킷이랑 신발은 고정해 줘", keep(OUTER, SHOES)),
        # 나머지
        ("다 그대로 둬", Heard(rest=Rest.KEEP)),
        ("치마로 바꾸고 나머지는 그대로", swap(SKIRT, rest=Rest.KEEP)),
        (
            "신발 빼고 다 그대로",
            Heard(rest=Rest.KEEP, apart=frozenset({SHOES})),
        ),
        ("다 바꿔 줘", Heard(rest=Rest.SWAP)),
        ("나머지는 다른 걸로", Heard(rest=Rest.SWAP)),
        (
            "재킷 말고 다 바꿔 줘",
            Heard(rest=Rest.SWAP, apart=frozenset({OUTER})),
        ),
        (
            "재킷은 그대로 두고 나머지 다 바꿔 줘",
            Heard(keep=frozenset({OUTER}), rest=Rest.SWAP),
        ),
        # 고정 풀기
        ("재킷 고정 풀어 줘", Heard(release=frozenset({OUTER}))),
        ("재킷은 고정하지 마", Heard(release=frozenset({OUTER}))),
        ("다 고정 풀어 줘", Heard(release_all=True)),
        (
            "재킷 고정 풀고 바꿔 줘",
            Heard(
                release=frozenset({OUTER}),
                swaps=(Want(part=OUTER, was=Kind.JACKET),),
            ),
        ),
    ],
)
def test_정해_둔_말을_알아듣는다(said: str, heard: Heard) -> None:
    assert understand(said) == heard


@pytest.mark.parametrize(
    "said",
    [
        # 두 번 부정하거나 끝에서 뒤집힌다
        "재킷은 안 바꾸면 안 돼",
        "재킷은 바꾸지 않으면 안 돼",
        "재킷은 그대로 두지 마",
        "재킷은 그대로 말고",
        "치마로 바꾸지 마",
        "치마로 바꾸면 안 돼",
        "치마로는 싫어",
        "치마는 별로야",
        "치마로 바꿔 주면 안 돼",
        "치마로 바꿔 달라고 한 적 없어",
        "신발 바꿔 달라는 말 아니야",
        "신발 그만 바꿔 줘",
        "신발 이만 바꿔 줘",
        "신발은 못 바꿔",
        "재킷은 그대로 두기 싫어",
        # 무엇을 어떻게 할지 정할 수 없다
        "치마 말고",
        "치마 말고 바꿔 줘",
        "신발 말고 다른 걸로",
        "검은 치마 말고 치마로",
        "치마 말고 치마로",
        "검은 바지 바꿔 줘",
        "재킷 대신 치마로",
        "재킷 말고 다른 거 바꿔 줘",
        "검은색으로 바꿔 줘",
        "이걸로 바꿔 줘",
        "바꿔 줘",
        "그대로",
        "재킷",
        "재킷이랑 신발 다 바꿔 줘",
        "재킷 빼고 신발 바꿔 줘",
        "다시 바꿔 줘",
        "검은 흰 치마로",
        # 앞뒤가 다르다
        "바지는 그대로, 치마로 바꿔 줘",
        "치마로, 바지로",
        "다 그대로 두고 다 바꿔 줘",
        "재킷 고정하고 재킷 고정 풀어 줘",
        # 묻는 말
        "치마로 바꿀까?",
        "재킷은 그대로?",
        "치마로 바꾸면 안 돼?",
        "신발 바꿨어?",
        # 정해 두지 않은 말
        "립 빼 줘",
        "가죽 치마로",
        "예산 10만원으로",
        "5만원 이하 치마로 바꿔 줘",
        "너무 튀지 않게",
        "Change the shoes",
        "ㅁㄴㅇㄹ",
        "",
        " , . ",
    ],
)
def test_뜻이_분명하지_않으면_아무것도_하지_않는다(said: str) -> None:
    heard = understand(said)
    assert heard.unknown
    assert heard._replace(unknown=()) == Heard()


def test_모르는_말이_섞이면_아는_말도_반영하지_않는다() -> None:
    heard = understand("재킷은 그대로. 바지는 힙하게 바꿔 줘. 신발 바꿔 줘")
    assert heard == Heard(unknown=("바지는 힙하게 바꿔 줘",))
