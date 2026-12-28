"""가상 입점사 상품 300개를 만든다. 언제 돌려도 같은 상품이 같은 ID로 나온다.

판매자, 브랜드, 상품명, 설명은 모두 여기서 지어낸 것이다.
그림은 draw.py가 그린다.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from random import Random
from uuid import NAMESPACE_URL, UUID, uuid5

from app.catalog.models import Measurements, Product, ProductSize, Seller
from app.contract import (
    Attributes,
    Category,
    Color,
    ColorName,
    Fit,
    Length,
    Material,
    Mood,
    Pattern,
    ProductKind,
)
from app.cosmetics.words import with_particle

# 카테고리마다 만들 수. 첫 검증 범위인 아우터, 하의, 립을 넉넉히 둔다
COUNTS = {
    Category.OUTER: 70,
    Category.BOTTOM: 70,
    Category.LIP: 50,
    Category.TOP: 50,
    Category.SHOES: 24,
    Category.SKINCARE: 22,
    Category.HAIRCARE: 14,
}

# 색 이름과 그림에 칠하는 RGB. 공통 속성의 Lab도 여기서 계산한다
RGB = {
    ColorName.BLACK: (32, 32, 34),
    ColorName.WHITE: (238, 236, 230),
    ColorName.GRAY: (139, 141, 144),
    ColorName.BEIGE: (210, 190, 156),
    ColorName.BROWN: (122, 82, 56),
    ColorName.KHAKI: (122, 122, 82),
    ColorName.NAVY: (36, 48, 82),
    ColorName.BLUE: (74, 123, 190),
    ColorName.GREEN: (66, 128, 88),
    ColorName.YELLOW: (232, 196, 72),
    ColorName.ORANGE: (222, 118, 66),
    ColorName.RED: (180, 44, 52),
    ColorName.PINK: (224, 128, 148),
    ColorName.PURPLE: (126, 86, 140),
}

COLOR_WORDS = {
    ColorName.BLACK: "블랙",
    ColorName.WHITE: "화이트",
    ColorName.GRAY: "그레이",
    ColorName.BEIGE: "베이지",
    ColorName.BROWN: "브라운",
    ColorName.KHAKI: "카키",
    ColorName.NAVY: "네이비",
    ColorName.BLUE: "블루",
    ColorName.GREEN: "그린",
    ColorName.YELLOW: "옐로",
    ColorName.ORANGE: "오렌지",
    ColorName.RED: "레드",
    ColorName.PINK: "핑크",
    ColorName.PURPLE: "퍼플",
}

MATERIAL_WORDS = {
    Material.COTTON: "코튼",
    Material.LINEN: "리넨",
    Material.WOOL: "울",
    Material.DENIM: "데님",
    Material.LEATHER: "레더",
    Material.FAUX_LEATHER: "비건 레더",
    Material.POLYESTER: "폴리",
    Material.NYLON: "나일론",
    Material.FLEECE: "플리스",
}

MOOD_WORDS = {
    Mood.MINIMAL: "군더더기 없이 깔끔한",
    Mood.CASUAL: "편하게 매일 쓰기 좋은",
    Mood.STREET: "스트릿 느낌이 나는",
    Mood.FORMAL: "단정하게 차려입기 좋은",
    Mood.ROMANTIC: "부드럽고 로맨틱한",
    Mood.SPORTY: "활동하기 좋은",
    Mood.VINTAGE: "빈티지 느낌이 나는",
}


@dataclass(frozen=True)
class Item:
    """상품 종류. shape는 그림의 모양이다."""

    name: str
    shape: str
    materials: tuple[Material, ...] = ()
    length: Length | None = None
    price: tuple[int, int] = (10_000, 30_000)


M = Material
ITEMS: dict[Category, tuple[Item, ...]] = {
    Category.OUTER: (
        Item("싱글 재킷", "jacket", (M.WOOL, M.COTTON, M.LINEN), Length.REGULAR,
             (59_000, 139_000)),
        Item("코트", "coat", (M.WOOL,), Length.LONG, (99_000, 229_000)),
        Item("블루종", "blouson", (M.NYLON, M.FAUX_LEATHER, M.LEATHER, M.DENIM),
             Length.SHORT, (49_000, 189_000)),
        Item("패딩", "puffer", (M.NYLON, M.POLYESTER), Length.REGULAR,
             (69_000, 199_000)),
        Item("후리스 집업", "blouson", (M.FLEECE,), Length.REGULAR, (39_000, 89_000)),
    ),
    Category.BOTTOM: (
        Item("슬랙스", "pants", (M.POLYESTER, M.WOOL), Length.LONG, (29_000, 79_000)),
        Item("청바지", "pants", (M.DENIM,), Length.LONG, (35_000, 89_000)),
        Item("와이드 팬츠", "wide_pants", (M.COTTON, M.LINEN, M.NYLON), Length.LONG,
             (29_000, 69_000)),
        Item("쇼츠", "shorts", (M.COTTON, M.DENIM, M.NYLON), Length.SHORT,
             (19_000, 45_000)),
        Item("미니 스커트", "mini_skirt", (M.DENIM, M.POLYESTER, M.FAUX_LEATHER),
             Length.SHORT, (25_000, 55_000)),
        Item("롱 스커트", "long_skirt", (M.COTTON, M.LINEN, M.POLYESTER), Length.LONG,
             (29_000, 69_000)),
    ),
    Category.TOP: (
        Item("반소매 티셔츠", "tee", (M.COTTON,), Length.REGULAR, (15_000, 39_000)),
        Item("셔츠", "shirt", (M.COTTON, M.LINEN), Length.REGULAR, (29_000, 69_000)),
        Item("니트", "sweater", (M.WOOL, M.COTTON), Length.REGULAR, (35_000, 89_000)),
        Item("후드", "hoodie", (M.COTTON, M.FLEECE), Length.REGULAR, (35_000, 79_000)),
    ),
    Category.SHOES: (
        Item("스니커즈", "sneakers", (M.LEATHER, M.FAUX_LEATHER, M.NYLON),
             price=(39_000, 129_000)),
        Item("로퍼", "loafers", (M.LEATHER, M.FAUX_LEATHER), price=(49_000, 139_000)),
        Item("앵클 부츠", "boots", (M.LEATHER, M.FAUX_LEATHER), price=(59_000, 169_000)),
    ),
    Category.LIP: (
        Item("벨벳 틴트", "tint", price=(9_000, 22_000)),
        Item("글로우 틴트", "tint", price=(9_000, 22_000)),
        Item("매트 립스틱", "lipstick", price=(12_000, 32_000)),
        Item("크림 립스틱", "lipstick", price=(12_000, 32_000)),
    ),
    Category.SKINCARE: (
        Item("수분 토너", "bottle", price=(12_000, 28_000)),
        Item("진정 세럼", "dropper", price=(18_000, 45_000)),
        Item("보습 크림", "jar", price=(15_000, 39_000)),
    ),
    Category.HAIRCARE: (
        Item("데일리 샴푸", "pump", price=(12_000, 28_000)),
        Item("트리트먼트", "jar", price=(12_000, 30_000)),
        Item("헤어 에센스", "dropper", price=(14_000, 32_000)),
    ),
}  # fmt: skip

# 판매자 → (브랜드, 파는 카테고리)
SELLERS = {
    "연습옷장": (("연습옷장", "페이크도어"), (Category.OUTER, Category.TOP)),
    "시연상회": (("시연상회", "목업스튜디오"), (Category.BOTTOM, Category.SHOES)),
    "모의공방": (("모의공방",), (Category.OUTER, Category.BOTTOM, Category.TOP)),
    "견본화장대": (
        ("견본화장대", "테스터랩"),
        (Category.LIP, Category.SKINCARE, Category.HAIRCARE),
    ),
}

LIP_COLORS = (
    ColorName.RED,
    ColorName.PINK,
    ColorName.ORANGE,
    ColorName.BROWN,
    ColorName.PURPLE,
)
CARE_COLORS = (ColorName.WHITE, ColorName.BEIGE, ColorName.GREEN, ColorName.BLUE)
CLOTHES = (Category.OUTER, Category.TOP, Category.BOTTOM)
# 이 수마다 하나는 실측이 없다. '핏 확인 불가'를 확인하는 상품이다
NO_MEASUREMENTS_EVERY = 7
BASE_DATE = datetime(2026, 12, 20, tzinfo=UTC)


def stable_id(key: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"trendfit:virtual:{key}")


def lab(color: ColorName) -> Color:
    """sRGB(D65)를 CIELAB으로 바꾼다."""
    r, g, b = (
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        for c in (v / 255 for v in RGB[color])
    )
    x, y, z = (
        t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116
        for t in (
            (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047,
            0.2126 * r + 0.7152 * g + 0.0722 * b,
            (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883,
        )
    )
    return Color(
        name=color,
        l=round(116 * y - 16, 1),
        a=round(500 * (x - y), 1),
        b=round(200 * (y - z), 1),
    )


def image_name(shape: str, color: ColorName, pattern: Pattern | None) -> str:
    return f"{shape}-{color}-{pattern or Pattern.SOLID}.png"


def measurements(shape: str, fit: Fit, step: int) -> Measurements:
    """step은 S=0부터. 핏이 넉넉할수록 단면이 크다."""
    ease = {Fit.SLIM: -2, Fit.REGULAR: 0, Fit.OVERSIZED: 5}[fit]
    if shape in ("pants", "wide_pants", "shorts"):
        length = 45 if shape == "shorts" else 100
        return Measurements(
            length=length + 2 * step,
            waist=34 + 2.5 * step,
            hip=46 + 2.5 * step + ease,
            thigh=(33 if shape == "wide_pants" else 28) + 1.5 * step + ease / 2,
            rise=28 + step,
        )
    if shape in ("mini_skirt", "long_skirt"):
        return Measurements(
            length=(38 if shape == "mini_skirt" else 80) + step,
            waist=32 + 2.5 * step,
            hip=44 + 2.5 * step + ease,
        )
    extra = {"coat": 4, "puffer": 6, "jacket": 2, "blouson": 3}.get(shape, 0)
    length = 105 if shape == "coat" else 66
    return Measurements(
        length=length + 2 * step,
        shoulder=43 + 1.5 * step + ease,
        chest=50 + 3 * step + ease + extra,
        sleeve=(22 if shape == "tee" else 59) + step,
    )


def sizes(
    rng: Random, category: Category, shape: str, fit: Fit | None, index: int
) -> list[ProductSize]:
    if category in CLOTHES:
        names: tuple[str, ...] = ("S", "M", "L", "XL")
    elif category is Category.SHOES:
        names = ("230", "240", "250", "260", "270", "280")
    else:
        names = ("단일",)
    sold_out = index % 23 == 11  # 통째로 품절인 상품도 조금 있어야 한다
    measured = category in CLOTHES and index % NO_MEASUREMENTS_EVERY != 3
    return [
        ProductSize(
            size=name,
            position=step,
            stock=0 if sold_out or rng.random() < 0.08 else rng.randint(1, 30),
            measurements=measurements(shape, fit, step) if measured and fit else None,
        )
        for step, name in enumerate(names)
    ]


def build() -> tuple[list[Seller], list[Product]]:
    rng = Random(38)
    sellers = [Seller(id=stable_id(name), name=name) for name in SELLERS]
    products: list[Product] = []
    names: set[str] = set()

    for category, count in COUNTS.items():
        shops = [
            (stable_id(seller), brand)
            for seller, (brands, sold) in SELLERS.items()
            if category in sold
            for brand in brands
        ]
        wearable = category in CLOTHES
        for index in range(count):
            item = ITEMS[category][index % len(ITEMS[category])]
            seller_id, brand = shops[index % len(shops)]
            material = rng.choice(item.materials) if item.materials else None
            fit = rng.choice(list(Fit)) if wearable else None
            pattern = None
            if wearable:
                pattern = Pattern.SOLID
                plain = material in (M.DENIM, M.LEATHER, M.FAUX_LEATHER)
                if not plain and rng.random() < 0.25:
                    pattern = rng.choice([p for p in Pattern if p != Pattern.SOLID])
            moods = (
                ()
                if category in (Category.SKINCARE, Category.HAIRCARE)
                else tuple(rng.sample(list(Mood), rng.randint(1, 2)))
            )
            palette = {
                Category.LIP: LIP_COLORS,
                Category.SKINCARE: CARE_COLORS,
                Category.HAIRCARE: CARE_COLORS,
            }.get(category, tuple(ColorName))

            color = rng.choice(palette)
            if material is M.DENIM:
                color = rng.choice((ColorName.BLUE, ColorName.NAVY, ColorName.BLACK))
            words = [MATERIAL_WORDS[material]] if material else []
            if category is Category.LIP:
                words = [f"{rng.randint(1, 40):02d}호"]
            if category in (Category.SKINCARE, Category.HAIRCARE):
                words = [f"No.{rng.randint(1, 90)}"]
            else:
                words.append(COLOR_WORDS[color])
            base = name = " ".join([*words, item.name])
            number = 1
            while name in names:  # 같은 이름은 번호를 붙여 가른다
                number += 1
                name = f"{base} {number}"
            names.add(name)

            price = rng.randrange(*item.price, 1_000)
            list_price = price
            if rng.random() < 0.3:  # 세일
                list_price = (
                    round(price / (1 - rng.choice((0.1, 0.2, 0.3))) / 100) * 100
                )

            mood_words = MOOD_WORDS[moods[0]] if moods else "매일 쓰기 좋은"
            said = with_particle(item.name, "이에요", "예요")
            material_text = f" {MATERIAL_WORDS[material]} 소재예요." if material else ""
            care = category in (Category.SKINCARE, Category.HAIRCARE)
            products.append(
                Product(
                    id=stable_id(f"{category}-{index}"),
                    kind=ProductKind.VIRTUAL_SELLER,
                    name=name,
                    price=price,
                    list_price=list_price,
                    seller_id=seller_id,
                    brand=brand,
                    description=f"{mood_words} {said}.{material_text}",
                    image_url="/api/product-images/"
                    + image_name(item.shape, color, pattern),
                    attributes=Attributes(
                        category=category,
                        # 기초·헤어 제품의 색은 용기 색이라 속성에 넣지 않는다
                        color=None if care else lab(color),
                        fit=fit,
                        pattern=pattern,
                        length=item.length,
                        materials=(material,) if material else (),
                        moods=moods,
                    ),
                    # '신상'을 가를 수 있게 두 달에 흩어 놓는다
                    created_at=BASE_DATE - timedelta(minutes=rng.randrange(86_400)),
                    sizes=sizes(rng, category, item.shape, fit, index),
                )
            )
    return sellers, products
