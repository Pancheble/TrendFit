"""화면 메뉴의 대분류와 소분류.

소분류는 DB에 두지 않고 상품의 카테고리와 이름으로 정한다. 위에서부터 처음 맞는 규칙
하나만 쓰므로 한 상품은 한 곳에만 들어간다. 이름으로 알 수 없으면 대분류에만 둔다.
규칙은 PostgreSQL 정규식이고 대소문자를 가리지 않는다.
"""

from typing import Any

from sqlalchemy import ColumnElement, and_, case, literal, or_, type_coerce
from sqlalchemy.dialects.postgresql import JSONB

from app.catalog.models import Product
from app.contract import Category as C

# 소분류가 하나도 없는 상품이 가는 곳
FALLBACK = {
    C.OUTER: "outer",
    C.TOP: "top",
    C.BOTTOM: "pants.cotton",
    C.DRESS: "dress",
    C.SHOES: "shoes",
    C.BAG: "bag",
    C.HAT: "acc.hat",
}


def _en(word: str) -> str:
    """영어 낱말. 상품명은 "Coat_BROWN"처럼 붙여 쓰기도 해서 \\y를 쓰지 않는다."""
    return f"(?<![a-z]){word}(?![a-z])"


_CLOTHES = (C.TOP, C.BOTTOM, C.OUTER, C.DRESS)
_TRAINING = "트레이닝|조거|(스웨트|스웻|트랙) ?(팬츠|바지)|jogger|(sweat|track) ?pants"

RULES: tuple[tuple[str, tuple[C, ...], str], ...] = (
    ("training.leggings", (C.TOP, C.BOTTOM), "레깅스|leggings"),
    (
        "training.set",
        _CLOTHES,
        f"(트레이닝|트랙 ?수트|스웨트|스웻).*(세트|셋업|{_en('set')})",
    ),
    ("training.pants", (C.BOTTOM,), _TRAINING),
    ("dress.jumpsuit", (C.DRESS, C.BOTTOM), "점프 ?[수슈]트|jumpsuit|오버롤|멜빵"),
    ("dress.twopiece", (C.DRESS,), f"투 ?피스|two ?piece|셋업|세트|{_en('set')}"),
    ("skirt.mini", (C.BOTTOM,), "(미니|숏|mini).*(스커트|치마|skirt)"),
    ("skirt.midi", (C.BOTTOM,), "스커트|치마|skirt"),
    ("dress.mini", (C.DRESS,), f"미니|{_en('mini')}"),
    ("dress.midi", (C.DRESS,), f"미디|{_en('midi')}"),
    (
        "dress.long",
        (C.DRESS,),
        f"롱(?! ?슬리브)|맥시|{_en('maxi')}|{_en('long')}(?! ?sleeve)",
    ),
    (
        "pants.shorts",
        (C.BOTTOM,),
        "반바지|숏 ?팬츠|쇼츠|숏츠|하프 ?팬츠|버뮤다|shorts|bermuda",
    ),
    ("pants.slacks", (C.BOTTOM,), "슬랙스|slacks"),
    (
        "pants.denim",
        (C.BOTTOM,),
        f"데님|청바지|denim|{_en('jeans?')}|(^|[ _])진([ _]|$)",
    ),
    ("outer.cardigan", (C.OUTER, C.TOP), "가디건|카디건|cardigan"),
    (
        "outer.mustang",
        (C.OUTER,),
        "무스탕|(^|[ _\\[(])퍼 ?(자켓|재킷|코트)|shearl?ing|mustang",
    ),
    ("outer.fleece", (C.OUTER,), "플리스|후리스|fleece"),
    ("outer.puffer", (C.OUTER,), f"패딩|푸퍼|다운|구스|puffer|{_en('down')}"),
    ("outer.coat", (C.OUTER,), f"코트|{_en('coat')}"),
    ("outer.windbreaker", (C.OUTER,), "바람막이|윈드|레인 ?[자재]|아노락|windbreaker"),
    ("outer.field", (C.OUTER,), "야상|필드 ?[자재]|사파리|m-?65"),
    ("outer.zipup", (C.OUTER,), "집업|점퍼|블루종|blouson|zip-?up"),
    ("outer.jacket", (C.OUTER,), "재킷|자켓|블레이저|jacket|blazer"),
    ("top.hoodie", (C.TOP,), f"후드|후디|{_en('hoodie?')}"),
    ("top.sweatshirt", (C.TOP,), "맨투맨|스웨트|스웻|sweatshirt"),
    ("top.vest", (C.TOP, C.OUTER), f"조끼|베스트|{_en('vest')}"),
    ("top.sleeveless", (C.TOP,), "민소매|나시|슬리브리스|sleeveless|탱크|캐미솔"),
    ("top.blouse", (C.TOP,), "블라우스|blouse"),
    ("top.knit", (C.TOP,), "니트|스웨터|knit|sweater"),
    (
        "top.shirt",
        (C.TOP,),
        f"(?<!티)(?<!티 )셔츠|남방|(?<![^a-z]t[- ])(?<!^t[- ]){_en('shirts?')}",
    ),
    ("top.longsleeve", (C.TOP,), "긴팔|긴소매|롱 ?슬리브|long ?sleeve"),
    ("top.shortsleeve", (C.TOP,), "반팔|반소매|숏 ?슬리브|short ?sleeve"),
    ("shoes.mules", (C.SHOES,), f"블로퍼|뮬|{_en('mules?')}"),
    ("shoes.slippers", (C.SHOES,), "슬리퍼|쪼리|플립 ?플롭|slipper"),
    ("shoes.sandals", (C.SHOES,), "샌들|sandal"),
    ("shoes.boots", (C.SHOES,), f"부츠|워커|{_en('boots?')}"),
    ("shoes.sneakers", (C.SHOES,), "스니커|운동화|sneaker"),
    ("shoes.loafers", (C.SHOES,), f"로퍼|플랫|loafer|{_en('flats?')}"),
    ("shoes.heels", (C.SHOES,), "힐|펌프스|heel|pumps"),
    ("shoes.dress", (C.SHOES,), "구두|옥스[퍼포]드|더비|oxford|derby"),
    ("bag.backpack", (C.BAG,), "백팩|배낭|backpack"),
    ("bag.cross", (C.BAG,), "크로스|메신저|cross"),
    ("bag.tote", (C.BAG,), "토트|tote"),
    ("bag.eco", (C.BAG,), "에코|캔버스 ?백|eco"),
    ("bag.shoulder", (C.BAG,), "숄더|호보|shoulder|hobo"),
    ("bag.clutch", (C.BAG,), "클러치|clutch"),
    ("bag.pouch", (C.BAG,), "파우치|pouch"),
    ("bag.carrier", (C.BAG,), "캐리어|suitcase|carrier"),
)

# 상품의 카테고리에 자리가 없는 소분류. 메뉴에는 보이지만 아직 상품이 없다
EMPTY = (
    "acc.muffler",
    "acc.gloves",
    "acc.belt",
    "acc.eyewear",
    "acc.wallet",
    "acc.socks",
    "jewelry.necklace",
    "jewelry.earring",
    "jewelry.ring",
    "jewelry.bracelet",
)

MENUS = frozenset(
    menu
    for shelf in (*(rule[0] for rule in RULES), *FALLBACK.values(), *EMPTY)
    for menu in (shelf, shelf.split(".")[0])
)


def shelf() -> ColumnElement[str]:
    """상품이 들어가는 칸. "top.hoodie"처럼 쓰고, 소분류를 모르면 "top"이다."""
    category = type_coerce(Product.attributes, JSONB)["category"].astext
    rules: list[tuple[Any, str]] = [
        (
            and_(
                category.in_([c.value for c in categories]),
                Product.name.regexp_match(pattern, flags="i"),
            ),
            name,
        )
        for name, categories, pattern in RULES
    ]
    rules += [(category == c.value, name) for c, name in FALLBACK.items()]
    return case(*rules, else_=literal(""))


def on_menu(menu: str) -> ColumnElement[bool]:
    """메뉴(대분류나 소분류)에 드는 상품을 고르는 조건."""
    where = shelf()
    return or_(where == menu, where.startswith(f"{menu}.", autoescape=True))
