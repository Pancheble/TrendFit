"""가상 입점사 화장품에 넣는 견본 전성분. 모두 지어낸 것이라 실제 제품과 상관이 없다.

실제 전성분처럼 표기를 섞고, 전성분이 없는 상품, 일부만 적힌 상품, 사전에 없는 이름이 든
상품을 일부러 둔다. 화면에는 견본이라고 표시하고 확보한 제품 수에는 넣지 않는다.
"""

from random import Random
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.contract import Category
from app.cosmetics import store
from app.cosmetics.models import IngredientList
from app.cosmetics.names import INGREDIENTS
from app.cosmetics.sources import SAMPLE


class Recipe(NamedTuple):
    base: tuple[str, ...]  # 늘 드는 성분
    extra: tuple[str, ...]  # 이 가운데 몇 개가 든다


PRESERVED = ("Phenoxyethanol", "Ethylhexylglycerin", "1,2-Hexanediol")
SCENT = ("Parfum", "Limonene", "Linalool")

RECIPES = {
    Category.SKINCARE: Recipe(
        ("Water", "Glycerin", "Butylene Glycol"),
        (
            "Niacinamide",
            "Sodium Hyaluronate",
            "Hyaluronic Acid",
            "Ceramide NP",
            "Panthenol",
            "Petrolatum",
            "Urea",
            "Squalane",
            "Centella Asiatica Extract",
            "Salicylic Acid",
            "Retinol",
            "Ascorbic Acid",
            "Tocopherol",
            "Alcohol",
            "Dimethicone",
        ),
    ),
    Category.HAIRCARE: Recipe(
        ("Water", "Glycerin", "Citric Acid"),
        (
            "Sodium Laureth Sulfate",
            "Cocamidopropyl Betaine",
            "Hydrolyzed Keratin",
            "Panthenol",
            "Dimethicone",
            "Behentrimonium Chloride",
            "Salicylic Acid",
            "Tocopheryl Acetate",
            "Alcohol Denat.",
            "Methylparaben",
        ),
    ),
    Category.LIP: Recipe(
        ("Ricinus Communis (Castor) Seed Oil", "Cera Alba", "Dimethicone"),
        (
            "Petrolatum",
            "Squalane",
            "Tocopherol",
            "Sodium Hyaluronate",
            "Butyrospermum Parkii (Shea) Butter",
            "Mica",
            "Propylparaben",
            "Lanolin",
        ),
    ),
}
# 같은 성분을 다르게 적는 방식. 없는 것은 INCI 이름이나 한글 이름으로 적는다
MIXED = {
    "Water": "AQUA/WATER/EAU",
    "Parfum": "PARFUM (FRAGRANCE)",
    "Ascorbic Acid": "L-Ascorbic Acid",
    "Niacinamide": "Niacinamide (5%)",
    "Ceramide NP": "Ceramide 3",
}


def write(category: Category, index: int, rng: Random) -> str:
    recipe = RECIPES[category]
    names = [
        *recipe.base,
        *rng.sample(recipe.extra, rng.randint(3, 6)),
        *rng.sample(PRESERVED, 2),
        *(SCENT[: rng.randint(1, 3)] if rng.random() < 0.5 else ()),
    ]
    style = index % 3
    if style == 0:
        written = [INGREDIENTS[name].korean for name in names]
    elif style == 1:
        written = names
    else:
        written = [MIXED.get(name, name.upper()) for name in names]
    if index % 7 == 3:
        written.append("견본전용추출물")  # 사전에 없는 이름
    text = ", ".join(written)
    if category is Category.LIP:  # 색조는 호수마다 다른 색소를 묶어 적는다
        text += ". [+/- CI 15850, CI 77491, CI 77891]"
    return text


def seed_ingredients(session: Session, products: list[Product]) -> None:
    """전성분이 없는 화장품에만 넣는다. 상품을 넣은 뒤에 부른다."""
    existing = set(session.scalars(select(IngredientList.product_id)))
    care = [p for p in products if p.attributes.category in RECIPES]
    for index, product in enumerate(care):
        if product.id in existing or index % 11 == 5:  # 전성분을 구하지 못한 상품
            continue
        category = product.attributes.category
        raw = write(category, index, Random(str(product.id)))
        partial = index % 13 == 6
        if partial:
            raw = ", ".join(raw.split(", ")[:3])
        store.put(session, product.id, raw, complete=not partial, source=SAMPLE)
