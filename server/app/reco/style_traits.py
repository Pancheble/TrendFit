"""상품 스키마 초안 v0.1(47열)을 상품 특성으로 바꾸는 표와 점수 규칙(#185).

스키마가 바뀌면 이 파일만 고친다. 계산(profile.py)은 특성의 이름을 모른다.

- 값이 비었거나, 모델이 읽은 값인데 신뢰도가 없으면 모르는 특성으로 둔다.
- 혼용률은 신뢰도 자리에 비율을 넣는다. 스판 5%는 그만큼 약하게 들어간다.
- 품절과 성별은 거르는 데만 쓰고(can_offer), 임베딩은 쓰지 않는다.
"""

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any, NamedTuple

from app.reco.models import ActionKind
from app.reco.preference import (
    HALF_LIFE_DAYS,
    PRIOR_STRENGTH,
    STRENGTH,
    SWAP_STRENGTH,
)
from app.reco.profile import Item, Rules

Row = Mapping[str, Any]
PRICE_BAND = "price_band"  # 스키마에 없는 열. 같은 분류의 가격끼리 견줘 만든다
MIN_PRICES = 6  # 같은 분류에 가격이 이만큼 없으면 가격대를 모른다. 정한 시작값이다


class Column(NamedTuple):
    trait: str
    column: str
    trust: str | None = None  # 신뢰도가 든 열. 없으면 판매처가 적은 값이라 1로 본다
    not_for: Collection[str] = ()  # 이 분류에서는 뜻이 없다


COLUMNS = (
    Column("color", "color_primary"),
    Column("pattern", "attr_pattern", "attr_pattern_conf"),
    Column("fit", "attr_fit", "attr_fit_conf"),
    Column("mood", "attr_mood", "attr_mood_conf"),
    Column("neckline", "attr_neckline", "attr_neckline_conf", ("bottom", "skirt")),
    Column("material", "material_parsed"),
    Column("price", PRICE_BAND),
    Column("brand", "brand"),
    Column("season", "season"),
)

# 모두 근거 없이 정한 시작값이다. 행동의 세기와 상한은 #143에서 @Pancheble이 정한다
RULES = Rules(
    strength={**STRENGTH, ActionKind.SWAP: SWAP_STRENGTH},
    caps={ActionKind.VIEW: 1.0},  # 구매 한 번(2)의 반
    importance={
        "color": 1.0,
        "pattern": 1.0,
        "fit": 1.0,
        "mood": 1.0,
        "neckline": 0.5,
        "material": 0.5,
        "price": 0.5,
        "brand": 0.5,
        "season": 0.25,
    },
    half_life_days=HALF_LIFE_DAYS,
    prior=PRIOR_STRENGTH,
    borrow=1.0,
    sure=0.5,
    guess=0.2,
    lift=1.5,
    sure_lines=6,
    guess_lines=3,
)


def _values(row: Row, column: Column) -> dict[str, float]:
    found = row.get(column.column)
    if not found or row.get("category_std") in column.not_for:
        return {}
    if not isinstance(found, str):  # 혼용률. PyArrow는 키와 값 쌍의 목록으로 준다
        return {str(name): share / 100 for name, share in dict(found).items() if share}
    trust = 1.0 if column.trust is None else row.get(column.trust)
    # NaN은 어떤 비교에도 거짓이라 여기서 걸린다
    return {found: float(trust)} if trust is not None and 0 < trust <= 1 else {}


def _price_bands(rows: Sequence[Row]) -> dict[str, str]:
    """상품 → low, mid, high. 더 싼 상품의 비율(같은 값은 반)로 셋으로 나눈다."""
    prices: defaultdict[str, list[int]] = defaultdict(list)
    for row in rows:
        if row.get("sale_price_krw"):
            prices[row["category_std"]].append(row["sale_price_krw"])
    bands = {}
    for row in rows:
        price, near = row.get("sale_price_krw"), prices[row["category_std"]]
        if price and len(near) >= MIN_PRICES:
            below = sum(p < price for p in near) + sum(p == price for p in near) / 2
            place = below / len(near)
            bands[row["item_id"]] = (
                "low" if place < 1 / 3 else "high" if place > 2 / 3 else "mid"
            )
    return bands


def to_items(
    rows: Iterable[Row], columns: Sequence[Column] = COLUMNS
) -> dict[str, Item]:
    """가격대를 견줘야 해서 상품을 한꺼번에 받는다. 분류를 모르는 상품은 뺀다."""
    known = [row for row in rows if row.get("category_std")]
    bands = _price_bands(known)
    items = {}
    for row in known:
        row = {**row, PRICE_BAND: bands.get(row["item_id"])}
        traits = {c.trait: found for c in columns if (found := _values(row, c))}
        items[row["item_id"]] = Item(row["item_id"], row["category_std"], traits)
    return items


def can_offer(row: Row, wanted: str | None = None) -> bool:
    """추천해도 되는 상품. 품절인지 모르면 뺀다. wanted는 men, women이다."""
    return row.get("is_sold_out") is False and (
        wanted is None or row.get("gender") in (wanted, "unisex")
    )
