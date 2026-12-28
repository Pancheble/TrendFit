from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    ColumnElement,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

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


class PaymentStatus(StrEnum):
    PENDING = "pending"  # 재고를 잡고 결제를 기다린다
    CONFIRMING = "confirming"  # 승인을 요청했다. 결과를 아직 모를 수 있다
    PAID = "paid"
    FAILED = "failed"  # 실패했거나, 그만뒀거나, 시간이 지났다. 재고를 돌려놓았다


class Payment(Base):
    """결제 한 번. 판매자가 여럿이어도 하나다. id가 결제대행사에 보내는 주문 번호다.

    상태는 늘 "지금 상태가 X일 때만 Y로"라는 UPDATE 한 문장으로 바꾼다. 같은 요청이
    겹쳐도 한 번만 바뀌고, 바꾼 쪽만 재고와 주문을 건드린다(payment.py).
    """

    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        # 한 사람이 재고를 두 번 잡지 못한다
        Index(
            "ix_payments_user_id_pending",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[PaymentStatus] = mapped_column(
        String, default=PaymentStatus.PENDING, index=True
    )
    name: Mapped[str]  # 결제창에 보이는 이름
    amount: Mapped[int]  # 재고를 잡을 때 서버가 계산한 값
    payment_key: Mapped[str | None] = mapped_column(unique=True)  # 결제대행사의 번호
    failure: Mapped[str | None]  # 실패한 이유. 화면에 보인다
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # 결제대행사에 마지막으로 물은 때
    asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class OrderStatus(StrEnum):
    PAID = "paid"
    CANCELING = "canceling"  # 취소를 요청했다. 결과를 아직 모를 수 있다
    CANCELED = "canceled"


class Order(Base):
    """판매자 한 곳의 주문. 결제가 끝나야 생기고, 취소도 이 단위로 한다."""

    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("payment_id", "seller_id", postgresql_nulls_not_distinct=True),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    payment_id: Mapped[UUID] = mapped_column(
        ForeignKey("payments.id", ondelete="CASCADE")
    )
    seller_id: Mapped[UUID | None] = mapped_column(ForeignKey("sellers.id"))
    status: Mapped[OrderStatus] = mapped_column(
        String, default=OrderStatus.PAID, index=True
    )
    total: Mapped[int]
    # 취소 한 번의 멱등키. 결과를 몰라 다시 물을 때 같은 값을 보낸다
    cancel_key: Mapped[UUID | None]
    asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    lines: Mapped[list["OrderLine"]] = relationship(order_by=lambda: BY_NAME)


class OrderLine(Base):
    """주문한 상품. 재고를 잡을 때의 이름과 가격을 남긴다.

    상품이 지워지거나 값이 바뀌어도 주문 내역은 그대로여서 외래 키를 걸지 않는다.
    """

    __tablename__ = "order_lines"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity_positive"),)

    payment_id: Mapped[UUID] = mapped_column(
        ForeignKey("payments.id", ondelete="CASCADE"), primary_key=True
    )
    product_id: Mapped[UUID] = mapped_column(primary_key=True)
    size: Mapped[str] = mapped_column(primary_key=True)
    quantity: Mapped[int]
    price: Mapped[int]
    name: Mapped[str]
    brand: Mapped[str | None]
    image_url: Mapped[str | None]
    seller_id: Mapped[UUID | None] = mapped_column(ForeignKey("sellers.id"))
    # 결제가 끝나면 채운다
    order_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )


# DB의 기본 정렬은 한글을 가나다순으로 세우지 않는다
BY_NAME: tuple[ColumnElement[str], ...] = (
    OrderLine.name.collate("C"),
    OrderLine.size.collate("C"),
)
