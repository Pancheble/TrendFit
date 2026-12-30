"""한 공급처 안에서 같은 상품을 찾는다. 분명한 것은 묶고, 애매한 짝은 사람에게 넘긴다.

공급처가 다르면 묶지 않는다. Open Beauty Facts(ODbL)는 다른 출처와 섞을 수 없다.
기준과 맞은 비율은 docs/validation/catalog-import.md에 있다.
"""

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from itertools import combinations
from typing import NamedTuple

from app.catalog.models import ItemData
from app.catalog.sources import ABO, RISE, fold
from app.contract import Category

# 사진의 모양 차이(256비트 중 다른 비트)와 색 차이(0~255의 평균). 사진을 보고 정했다
SAME_SHAPE, SAME_COLOR = 4, 1.0
NEAR_SHAPE, NEAR_COLOR = 15, 3.0


class Entry(NamedTuple):
    data: ItemData
    signature: str | None


Pair = tuple[str, str]


class Groups:
    """서로 같은 것을 이어 붙인다(union-find). 대표는 가장 작은 번호다."""

    def __init__(self, ids: Iterable[str]) -> None:
        self.parent = {i: i for i in ids}

    def find(self, one: str) -> str:
        while self.parent[one] != one:
            self.parent[one] = self.parent[self.parent[one]]
            one = self.parent[one]
        return one

    def join(self, one: str, other: str) -> None:
        low, high = sorted((self.find(one), self.find(other)))
        self.parent[high] = low

    def all(self) -> dict[str, list[str]]:
        found: defaultdict[str, list[str]] = defaultdict(list)
        for i in self.parent:
            found[self.find(i)].append(i)
        return dict(found)


def find(
    source: str, entries: Mapping[str, Entry], decided: Mapping[Pair, bool]
) -> tuple[dict[str, list[str]], dict[Pair, str]]:
    """(대표 → 묶인 번호들, 애매한 짝 → 이유). decided는 사람이 이미 정한 짝이다."""
    groups = Groups(sorted(entries))
    rules = {ABO: _abo, RISE: _rise}.get(source, _obf)
    unsure = list(rules(entries, groups))
    for (one, other), same in decided.items():
        if same and one in entries and other in entries:
            groups.join(one, other)
    pairs: dict[Pair, str] = {}
    for one, other, reason in unsure:
        low, high = sorted((groups.find(one), groups.find(other)))
        if low != high and (low, high) not in decided:
            pairs.setdefault((low, high), reason)
    return groups.all(), pairs


def _join_all(groups: Groups, buckets: Iterable[list[str]]) -> None:
    for first, *rest in buckets:
        for other in rest:
            groups.join(first, other)


def _abo(
    entries: Mapping[str, Entry], groups: Groups
) -> Iterator[tuple[str, str, str]]:
    listings: defaultdict[str, list[str]] = defaultdict(list)
    photos: defaultdict[str, dict[str, list[str]]] = defaultdict(dict)
    models: defaultdict[tuple[str, str, str], list[str]] = defaultdict(list)
    for i, (data, _) in entries.items():
        listings[i.split("@")[0]].append(i)
        if data.photo:
            photos[data.photo].setdefault(key(data.brand), []).append(i)
        if data.model and data.color:
            models[key(data.brand), key(data.model), data.color].append(i)
    for brands in photos.values():
        _join_all(groups, brands.values())  # 색과 모양이 같고 사이즈만 다르다
        for (one, *_), (other, *_) in combinations(brands.values(), 2):
            if same_model(entries[one].data, entries[other].data):
                groups.join(one, other)
            else:
                yield one, other, "사진은 같은데 브랜드와 모델 번호가 다름"
    # 나라마다 대표로 보이는 색이 달라서 번호가 같아도 다른 색일 수 있다
    for first, *rest in listings.values():
        for other in rest:
            if entries[first].data.photo and entries[other].data.photo:
                yield first, other, "상품 번호는 같은데 사진이 다름"
            else:
                groups.join(first, other)
    for first, *rest in models.values():
        for other in rest:
            yield first, other, "모델 번호와 색은 같은데 사진이 다름"
    for one, other, shape, color in _near(entries, groups):
        a, b = entries[one].data, entries[other].data
        if a.color and b.color and a.color != b.color:
            continue
        if shape <= SAME_SHAPE and color < SAME_COLOR and same_model(a, b):
            groups.join(one, other)
        else:
            yield one, other, "사진이 거의 같음"


def _obf(
    entries: Mapping[str, Entry], groups: Groups
) -> Iterator[tuple[str, str, str]]:
    codes: defaultdict[str, list[str]] = defaultdict(list)
    named: defaultdict[tuple[str, str], list[str]] = defaultdict(list)
    for i, (data, _) in entries.items():
        codes[i.lstrip("0")].append(i)  # 앞의 0만 다른 같은 바코드
        if data.brand:
            named[key(data.brand), words(data.name, data.brand)].append(i)
    _join_all(groups, codes.values())
    for members in named.values():
        for one, other in combinations(members, 2):
            a, b = entries[one].data, entries[other].data
            sizes = {amount(a.quantity), amount(b.quantity)}
            if len(sizes - {None}) == 2:
                continue  # 용량이 다르면 다른 상품이다
            # 립은 호수가 달라도 성분까지 같을 수 있다
            sure = None not in sizes and a.category is not Category.LIP
            if sure and key(a.ingredients) == key(b.ingredients):
                groups.join(one, other)
            else:
                yield one, other, "브랜드와 이름은 같은데 용량, 성분, 호수를 확인 못 함"
    # 사용자가 찍은 사진이라 같은 사진이어도 저절로 묶지 않는다
    for one, other, shape, color in _near(entries, groups):
        a, b = entries[one].data, entries[other].data
        if shape <= SAME_SHAPE and color < NEAR_COLOR and numbers(a) == numbers(b):
            yield one, other, "사진이 거의 같음"


def _rise(
    entries: Mapping[str, Entry], groups: Groups
) -> Iterator[tuple[str, str, str]]:
    # 한 줄이 실제 옷 한 벌이다. 같은 디자인이 두 벌일 수 있어 저절로 묶지 않는다
    for one, other, _, _ in _near(entries, groups):
        yield one, other, "사진이 거의 같음"


def _near(
    entries: Mapping[str, Entry], groups: Groups
) -> Iterator[tuple[str, str, int, float]]:
    """브랜드가 같고 사진이 비슷한 짝. 이미 묶인 것끼리는 견주지 않는다."""
    brands: defaultdict[str, dict[tuple[str, str], tuple[str, int, bytes]]]
    brands = defaultdict(dict)
    for i, (data, signature) in entries.items():
        if signature:
            shape, color = int(signature[:64], 16), bytes.fromhex(signature[64:])
            # 묶음마다 같은 사진은 한 번만 견준다
            photo = (signature, groups.find(i))
            brands[key(data.brand)].setdefault(photo, (i, shape, color))
    # ponytail: 브랜드 안에서 모두 견준다(제곱). 브랜드 하나가 1만 장을 넘으면 바꾼다
    for photos in brands.values():
        for (one, a, x), (other, b, y) in combinations(photos.values(), 2):
            shape = (a ^ b).bit_count()
            if shape <= NEAR_SHAPE:
                gap = sum(abs(p - q) for p, q in zip(x, y, strict=True)) / len(x)
                if gap < NEAR_COLOR and groups.find(one) != groups.find(other):
                    yield one, other, shape, gap


def same_model(a: ItemData, b: ItemData) -> bool:
    """모델 번호가 다르다고 적혀 있지 않다."""
    return not (a.model and b.model) or key(a.model) == key(b.model)


def key(text: str | None) -> str:
    return re.sub(r"[\W_]+", "", fold(text or ""))


def words(name: str, brand: str) -> str:
    """이름의 낱말을 순서 없이. 브랜드와 용량은 뺀다."""
    plain = re.sub(AMOUNT, " ", fold(name))
    return " ".join(
        sorted(
            set(re.findall(r"[^\W_]+", plain))
            - set(re.findall(r"[^\W_]+", fold(brand)))
        )
    )


AMOUNT = re.compile(
    r"(?:(\d+) ?x ?)?(\d+(?:[.,]\d+)?)\s*(ml|cl|l|litre|liter|kg|g|gr|fl\.? ?oz|oz)\b"
)
UNIT = {"cl": 10.0, "l": 1000.0, "litre": 1000.0, "liter": 1000.0, "kg": 1000.0}


def amount(quantity: str | None) -> tuple[float, str] | None:
    """'0,2 L'와 '200 ml'를 같게 본다. 묶음은 곱한다. 온스는 어림한 값이라 그대로 둔다."""
    found = AMOUNT.search(fold(quantity or ""))
    if not found:
        return None
    unit = found[3]
    kind = "oz" if "oz" in unit else "g" if unit in ("g", "gr", "kg") else "ml"
    each = float(found[2].replace(",", ".")) * UNIT.get(unit, 1.0)
    return each * int(found[1] or 1), kind


def numbers(data: ItemData) -> list[str]:
    """이름의 숫자. 호수(040, 050)나 차단 지수가 다르면 다른 상품이다."""
    return re.findall(r"\d+", data.name)
