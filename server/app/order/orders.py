"""결제와 주문 API. 재고와 상태를 바꾸는 규칙은 payment.py에 있다."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.catalog.models import Seller
from app.db import SessionDep
from app.order import toss
from app.order.models import (
    BY_NAME,
    Order,
    OrderLine,
    OrderStatus,
    Payment,
    PaymentStatus,
)
from app.order.payment import ASK_AGAIN, TIMED_OUT, cancel, fail, reserve, settle
from app.shop.auth import CurrentUser
from app.shop.router import errors

router = APIRouter(tags=["order"])


class PaymentConfig(BaseModel):
    client_key: str | None  # null이면 결제 키가 없어 결제할 수 없다


class StartPayment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: int  # 화면에 보인 결제 금액. 서버의 계산과 다르면 거절한다


class ConfirmPayment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payment_key: Annotated[str, Field(min_length=1, max_length=200)]
    amount: int


class LineOut(BaseModel):
    product_id: UUID
    size: str
    quantity: int
    price: int  # 주문할 때의 가격
    name: str
    brand: str | None
    image_url: str | None


class OrderOut(BaseModel):
    """판매자 한 곳의 주문."""

    id: UUID
    seller_name: str | None
    status: OrderStatus
    total: int
    created_at: datetime
    lines: list[LineOut]


class PaymentOut(BaseModel):
    id: UUID
    name: str
    amount: int
    status: PaymentStatus
    orders: list[OrderOut]  # 결제가 끝나야 채워진다


class OwnedItem(BaseModel):
    """산 상품. 취소한 주문의 상품은 들어 있지 않다."""

    product_id: UUID
    size: str
    name: str
    brand: str | None
    image_url: str | None


def read_orders(session: Session, user_id: UUID, *only: object) -> list[OrderOut]:
    rows = session.execute(
        select(Order, Seller.name)
        .join(Payment, Payment.id == Order.payment_id)
        .outerjoin(Seller, Seller.id == Order.seller_id)
        .where(Payment.user_id == user_id, *only)  # type: ignore[arg-type]
        .order_by(Order.created_at.desc(), Seller.name.collate("C"), Order.id)
        .options(selectinload(Order.lines))
        .execution_options(populate_existing=True)
    )
    return [
        OrderOut(
            id=order.id,
            seller_name=seller_name,
            status=order.status,
            total=order.total,
            created_at=order.created_at,
            lines=[
                LineOut.model_validate(line, from_attributes=True)
                for line in order.lines
            ],
        )
        for order, seller_name in rows
    ]


def payment_out(session: Session, payment: Payment) -> PaymentOut:
    return PaymentOut(
        id=payment.id,
        name=payment.name,
        amount=payment.amount,
        status=payment.status,
        orders=read_orders(session, payment.user_id, Order.payment_id == payment.id),
    )


@router.get("/payments/config")
def payment_config() -> PaymentConfig:
    return PaymentConfig(client_key=toss.client_key())


@router.post("/me/payments", status_code=201, responses=errors(401, 409, 503))
def start_payment(
    body: StartPayment, user: CurrentUser, session: SessionDep
) -> PaymentOut:
    """장바구니에서 고른 상품의 재고를 잡는다. 결제창은 이 뒤에 연다."""
    if toss.client_key() is None:
        raise HTTPException(503, "결제 키가 없어 지금은 결제할 수 없어요")
    return payment_out(session, reserve(session, user.id, body.amount))


@router.post("/me/payments/{payment_id}/confirm", responses=errors(401, 404, 409))
def confirm_payment(
    payment_id: UUID, body: ConfirmPayment, user: CurrentUser, session: SessionDep
) -> PaymentOut:
    """결제창에서 돌아온 뒤 승인한다. 같은 요청을 여러 번 보내도 된다.

    `confirming`이면 결과를 아직 모르는 것이니 잠시 뒤 같은 요청을 다시 보낸다.
    """
    found = session.execute(
        select(
            Payment,
            (Payment.expires_at <= func.now()).label("late"),
            (Payment.asked_at <= func.now() - ASK_AGAIN).label("ask_again"),
        )
        .where(Payment.id == payment_id, Payment.user_id == user.id)
        .with_for_update()
    ).one_or_none()
    if found is None:
        raise HTTPException(404, "없는 결제예요")
    payment, late, ask_again = found

    if payment.status == PaymentStatus.PENDING:
        reason = None
        if body.amount != payment.amount:
            reason = "결제 금액이 주문 금액과 달라 결제하지 않았어요"
        elif late:
            reason = TIMED_OUT
        if reason:
            fail(session, payment_id, PaymentStatus.PENDING, reason)
        else:
            payment.status = PaymentStatus.CONFIRMING
            payment.payment_key = body.payment_key
            payment.asked_at = func.now()
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                raise HTTPException(409, "다른 주문에 쓴 결제예요") from None
            settle(session, payment_id, again=False)
    elif payment.payment_key not in (None, body.payment_key):
        raise HTTPException(409, "이미 다른 결제로 처리한 주문이에요")
    elif payment.status == PaymentStatus.CONFIRMING and ask_again:
        settle(session, payment_id, again=True)

    session.refresh(payment)
    if payment.status == PaymentStatus.FAILED:
        raise HTTPException(409, payment.failure or "결제하지 못했어요")
    return payment_out(session, payment)


@router.post(
    "/me/payments/{payment_id}/release", status_code=204, responses=errors(401)
)
def release_payment(payment_id: UUID, user: CurrentUser, session: SessionDep) -> None:
    """결제창을 닫거나 실패했을 때 잡아 둔 재고를 바로 돌려놓는다.

    이미 승인을 요청했거나 끝난 결제, 남의 결제는 건드리지 않는다.
    """
    mine = session.scalar(
        select(Payment.id).where(Payment.id == payment_id, Payment.user_id == user.id)
    )
    if mine:
        fail(session, mine, PaymentStatus.PENDING, "결제를 그만뒀어요")


@router.get("/me/orders", responses=errors(401))
def list_orders(user: CurrentUser, session: SessionDep) -> list[OrderOut]:
    return read_orders(session, user.id)


@router.post("/me/orders/{order_id}/cancel", responses=errors(401, 404, 409))
def cancel_order(order_id: UUID, user: CurrentUser, session: SessionDep) -> OrderOut:
    """판매자 한 곳의 주문을 취소한다. `canceling`이면 결과를 확인하는 중이다."""
    if not read_orders(session, user.id, Order.id == order_id):
        raise HTTPException(404, "없는 주문이에요")
    cancel(session, order_id)
    return read_orders(session, user.id, Order.id == order_id)[0]


@router.get("/me/owned", responses=errors(401))
def list_owned(user: CurrentUser, session: SessionDep) -> list[OwnedItem]:
    """산 상품이 곧 가진 상품이다. 따로 저장하지 않아 주문과 어긋날 수 없다."""
    lines = session.scalars(
        select(OrderLine)
        .join(Order, Order.id == OrderLine.order_id)
        .join(Payment, Payment.id == Order.payment_id)
        .where(Payment.user_id == user.id, Order.status != OrderStatus.CANCELED)
        .order_by(Order.created_at.desc(), *BY_NAME)
    )
    # 같은 상품과 사이즈를 여러 번 사도 하나로, 마지막에 산 순서로 보인다
    owned: dict[tuple[UUID, str], OrderLine] = {}
    for line in lines:
        owned.setdefault((line.product_id, line.size), line)
    return [
        OwnedItem.model_validate(line, from_attributes=True) for line in owned.values()
    ]
