"""화면에서 고른 남녀. 그쪽 옷과 공용 옷만 보인다."""

from typing import Literal

from sqlalchemy import ColumnElement, true

from app.catalog.models import Product
from app.contract import Gender

Side = Literal[Gender.MALE, Gender.FEMALE] | None


def on_side(side: Side) -> ColumnElement[bool]:
    """고르지 않았으면 거르지 않는다."""
    return Product.gender.in_([side, Gender.UNISEX]) if side else true()
