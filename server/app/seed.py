"""가상 입점사 상품을 넣는다. 여러 번 돌려도 늘어나지 않는다.

이미 있는 상품은 건드리지 않는다. 그래야 다시 띄워도 팔린 재고가 되살아나지 않는다.
"""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.catalog.virtual import build
from app.cosmetics.sample import seed_ingredients
from app.db import get_engine
from app.outfit.seed import seed_outfits

logger = logging.getLogger(__name__)


def missing(product: Product) -> str | None:
    """등록할 수 없는 이유. 파는 상품은 가격까지 있어야 한다."""
    if not product.name:
        return "이름 없음"
    return "가격 없음" if product.price is None else None


def seed(session: Session) -> None:
    sellers, built = build()
    products = []
    for product in built:
        if reason := missing(product):
            logger.warning("뺀 상품: %s (%s)", product.name or product.id, reason)
        else:
            products.append(product)
    existing = set(session.scalars(select(Product.id)))
    for seller in sellers:
        session.merge(seller)
    session.flush()
    session.add_all(p for p in products if p.id not in existing)
    session.flush()
    seed_outfits(session, products)
    seed_ingredients(session, products)
    session.commit()


if __name__ == "__main__":
    with Session(get_engine()) as session:
        seed(session)
