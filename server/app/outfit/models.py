from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

import app.shop.models  # noqa: F401  users 표를 알아야 app.seed가 혼자서도 코디를 넣는다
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
    """사람이 미리 묶은 코디(MVP)와, 회원이 그것을 말로 고쳐 저장한 코디."""

    __tablename__ = "outfits"
    # 고친 코디는 회원마다 같은 이름을 쓴다
    __table_args__ = (
        Index(
            "uq_outfits_shared_name",
            "name",
            unique=True,
            postgresql_where=text("user_id IS NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    # 고쳐서 저장한 회원. 그 사람에게만 보인다. 미리 묶은 코디는 null이다
    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str]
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
