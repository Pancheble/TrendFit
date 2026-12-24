from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.catalog.models import Product
from app.db import Base


class OutfitItem(Base):
    """코디의 상품 하나. 칸(아우터, 하의, 립 등)은 상품의 카테고리다."""

    __tablename__ = "outfit_items"
    __table_args__ = (UniqueConstraint("outfit_id", "product_id"),)

    outfit_id: Mapped[UUID] = mapped_column(
        ForeignKey("outfits.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE")
    )
    product: Mapped[Product] = relationship()


class Outfit(Base):
    """사람이 미리 묶은 코디(MVP). 조합 알고리즘은 4단계에서 만든다."""

    __tablename__ = "outfits"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    position: Mapped[int]  # 목록에서 보이는 순서
    items: Mapped[list[OutfitItem]] = relationship(
        order_by=OutfitItem.position, cascade="all, delete-orphan"
    )


class OutfitSave(Base):
    """저장한 코디"""

    __tablename__ = "outfit_saves"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    outfit_id: Mapped[UUID] = mapped_column(
        ForeignKey("outfits.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
