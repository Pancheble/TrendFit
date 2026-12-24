from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class CartItem(Base):
    """장바구니 한 줄. 가격은 담지 않고 볼 때마다 상품의 지금 값을 쓴다."""

    __tablename__ = "cart_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["product_id", "size"],
            ["product_sizes.product_id", "product_sizes.size"],
            ondelete="CASCADE",
        ),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    product_id: Mapped[UUID] = mapped_column(primary_key=True)
    size: Mapped[str] = mapped_column(primary_key=True)
    quantity: Mapped[int]
    # 이번에 주문할 줄만 합계에 넣는다
    selected: Mapped[bool] = mapped_column(server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
