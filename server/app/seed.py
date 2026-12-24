"""가상 입점사 상품을 넣는다. 여러 번 돌려도 늘어나지 않는다.

이미 있는 상품은 건드리지 않는다. 그래야 다시 띄워도 팔린 재고가 되살아나지 않는다.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.catalog.virtual import build
from app.cosmetics.sample import seed_ingredients
from app.db import get_engine
from app.outfit.seed import seed_outfits


def seed(session: Session) -> None:
    sellers, products = build()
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
