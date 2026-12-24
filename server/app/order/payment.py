"""재고를 잡고, 결제를 승인하고, 주문을 나누고, 취소한다. 화면이 부르는 API는 orders.py다.

순서는 늘 같다.
1. 할 일을 DB에 적고 commit한다(confirming, canceling).
2. DB 연결을 놓고 결제대행사를 부른다.
3. 답을 받으면 마무리한다. 답이 없으면 그대로 두고 `sweep`이 다시 묻는다.

1번이 먼저라서 2번에서 서버가 죽거나 답이 끊겨도, 돈은 나갔는데 주문이 없는 일이나
승인된 결제의 재고를 돌려놓는 일이 생기지 않는다.
"""

import logging
from collections.abc import Callable, Iterable
from datetime import timedelta
from itertools import groupby
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import delete, func, select, tuple_, update
from sqlalchemy.orm import Session

from app.catalog.models import Product, ProductSize
from app.contract import ProductKind
from app.order import toss
from app.order.models import (
    CartItem,
    Order,
    OrderLine,
    OrderStatus,
    Payment,
    PaymentStatus,
)
from app.order.router import CartStatus, read_cart
from app.reco.log import record_purchase
from app.reco.models import ActionKind
from app.shop.models import User

logger = logging.getLogger(__name__)

# 재고를 잡아 두는 시간. 토스의 결제 인증이 유효한 10분과 맞춘 시작값이다
HOLD = timedelta(minutes=10)
# 답을 기다리는 시간(toss.TIMEOUT)이 확실히 지난 뒤에 다시 묻는다
ASK_AGAIN = timedelta(seconds=toss.TIMEOUT + 5)

TIMED_OUT = "결제 시간이 지나 재고를 돌려놓았어요. 장바구니에서 다시 주문해 주세요"


def give_back(session: Session, lines: Iterable[OrderLine]) -> None:
    """잡아 둔 재고를 돌려놓는다. 잠그는 순서는 reserve와 같다."""
    for line in sorted(lines, key=lambda line: (line.product_id, line.size)):
        session.execute(
            update(ProductSize)
            .where(
                ProductSize.product_id == line.product_id,
                ProductSize.size == line.size,
            )
            .values(stock=ProductSize.stock + line.quantity)
        )


def fail(session: Session, payment_id: UUID, was: PaymentStatus, reason: str) -> bool:
    """결제를 끝내고 재고를 돌려놓는다. 그 사이 상태가 바뀌었으면 아무것도 안 한다."""
    failed = session.scalar(
        update(Payment)
        .where(Payment.id == payment_id, Payment.status == was)
        .values(status=PaymentStatus.FAILED, failure=reason)
        .returning(Payment.id)
    )
    if failed:
        give_back(
            session,
            session.scalars(
                select(OrderLine).where(OrderLine.payment_id == payment_id)
            ),
        )
    session.commit()
    return failed is not None


def reserve(session: Session, user_id: UUID, amount: int) -> Payment:
    """장바구니에서 고른 줄의 재고를 잡는다. 하나라도 모자라면 아무것도 잡지 않는다."""
    # 결제창을 닫고 다시 온 사람이 자기가 잡아 둔 재고에 막히지 않게 한다
    before = session.scalar(
        select(Payment.id).where(
            Payment.user_id == user_id, Payment.status == PaymentStatus.PENDING
        )
    )
    if before:
        fail(session, before, PaymentStatus.PENDING, "새로 주문해서 그만둔 결제예요")

    # 같은 사람의 요청을 한 줄로 세운다
    session.execute(select(User.id).where(User.id == user_id).with_for_update())
    if session.scalar(
        select(Payment.id).where(
            Payment.user_id == user_id,
            Payment.status.in_([PaymentStatus.PENDING, PaymentStatus.CONFIRMING]),
        )
    ):
        raise HTTPException(409, "앞의 결제를 확인하고 있어요. 잠시 뒤에 해 주세요")

    # 장바구니 화면과 같은 계산을 쓴다
    cart = read_cart(session, user_id)
    lines = [
        line
        for group in cart.groups
        for line in group.items
        if line.selected and line.status is CartStatus.OK
    ]
    if not lines:
        raise HTTPException(409, "주문할 상품이 없어요")
    if cart.total != amount:
        raise HTTPException(
            409, "가격이나 재고가 바뀌었어요. 장바구니에서 다시 확인해 주세요"
        )

    first = lines[0].name[:80]  # 결제창의 이름은 100자까지다
    payment = Payment(
        user_id=user_id,
        name=f"{first} 외 {len(lines) - 1}건" if len(lines) > 1 else first,
        amount=amount,
        expires_at=func.now() + HOLD,
    )
    session.add(payment)
    session.flush()
    # 잠그는 순서를 같게 해서 동시에 주문해도 교착하지 않는다
    for line in sorted(lines, key=lambda line: (line.product_id, line.size)):
        product = session.get_one(Product, line.product_id)
        if product.kind is not ProductKind.VIRTUAL_SELLER:
            raise HTTPException(409, f"{line.name}: 여기서 살 수 없는 상품이에요")
        # 확인과 빼기가 한 문장이라, 하나 남은 상품은 한 명만 잡는다
        held = session.scalar(
            update(ProductSize)
            .where(
                ProductSize.product_id == line.product_id,
                ProductSize.size == line.size,
                ProductSize.stock >= line.quantity,
            )
            .values(stock=ProductSize.stock - line.quantity)
            .returning(ProductSize.stock)
        )
        if held is None:  # commit하지 않아 앞에서 잡은 것도 되돌아간다
            raise HTTPException(409, f"{line.name}: 방금 재고가 모자라게 됐어요")
        session.add(
            OrderLine(
                payment_id=payment.id,
                product_id=line.product_id,
                size=line.size,
                quantity=line.quantity,
                price=line.price,
                name=line.name,
                brand=line.brand,
                image_url=line.image_url,
                seller_id=product.seller_id,
            )
        )
    session.commit()
    return payment


def approve(payment_key: str, payment_id: UUID, amount: int, again: bool) -> str | None:
    """승인됐으면 None, 안 됐으면 이유. 모르면 toss.Unknown을 낸다."""
    order_id = str(payment_id)
    answer = toss.find(payment_key) if again else None
    if again and (
        answer is None or answer["status"] in ("EXPIRED", "ABORTED", "CANCELED")
    ):
        return TIMED_OUT
    if answer is None or answer["status"] in ("READY", "IN_PROGRESS"):
        try:
            answer = toss.confirm(payment_key, order_id, amount)
        except toss.Refused as error:
            if error.code != "ALREADY_PROCESSED_PAYMENT":
                return error.message
            answer = toss.find(payment_key)
            if answer is None:
                return error.message
    # 다른 주문에서 끝난 결제 번호를 다시 보낸 것이면 여기서 걸린다
    if answer["orderId"] != order_id or answer["totalAmount"] != amount:
        return "이 주문의 결제가 아니에요"
    if answer["status"] != "DONE":
        # 가상계좌처럼 돈이 나중에 들어오는 수단은 재고를 그때까지 잡아 둘 수 없다
        try:
            toss.cancel(payment_key, "지원하지 않는 결제 수단", f"drop-{order_id}")
        except toss.Refused as error:  # 아직 돈이 들어오지 않아 주문만 끝내면 된다
            logger.warning("버릴 결제를 취소하지 못함: %s (%s)", order_id, error)
        return "바로 결제되는 수단만 쓸 수 있어요. 다른 결제 수단을 골라 주세요"
    return None


def settle(session: Session, payment_id: UUID, again: bool) -> None:
    """승인을 요청한 결제의 결과를 알아내 마무리한다. 여러 번 불러도 주문은 하나다."""
    asked = session.execute(
        update(Payment)
        .where(Payment.id == payment_id, Payment.status == PaymentStatus.CONFIRMING)
        .values(asked_at=func.now())
        .returning(Payment.payment_key, Payment.amount)
    ).one_or_none()
    session.commit()  # 부르는 동안 DB 연결을 잡고 있지 않는다
    if asked is None:
        return
    try:
        reason = approve(asked.payment_key, payment_id, asked.amount, again)
    except toss.Unknown as error:
        logger.warning("결제 결과를 모름: %s (%s)", payment_id, error)
        return
    if reason is not None:
        fail(session, payment_id, PaymentStatus.CONFIRMING, reason)
        return

    user_id = session.scalar(
        update(Payment)
        .where(Payment.id == payment_id, Payment.status == PaymentStatus.CONFIRMING)
        .values(status=PaymentStatus.PAID)
        .returning(Payment.user_id)
    )
    if user_id is None:  # 같은 요청이 먼저 마무리했다
        session.rollback()
        return
    lines = session.scalars(
        select(OrderLine).where(OrderLine.payment_id == payment_id)
    ).all()
    by_seller = sorted(lines, key=lambda line: str(line.seller_id))
    for seller_id, group in groupby(by_seller, key=lambda line: line.seller_id):
        bought = list(group)
        order = Order(
            payment_id=payment_id,
            seller_id=seller_id,
            total=sum(line.price * line.quantity for line in bought),
            lines=bought,
        )
        session.add(order)
        session.flush()
        record_purchase(session, user_id, order.id, items(bought))
    session.execute(
        delete(CartItem).where(
            CartItem.user_id == user_id,
            tuple_(CartItem.product_id, CartItem.size).in_(
                [(line.product_id, line.size) for line in lines]
            ),
        )
    )
    session.commit()


def items(lines: Iterable[OrderLine]) -> list[tuple[UUID, str, int]]:
    return [(line.product_id, line.size, line.quantity) for line in lines]


def cancel(session: Session, order_id: UUID) -> None:
    """주문 하나를 취소한다. 다른 판매자의 주문은 그대로다."""
    claimed = session.scalar(
        update(Order)
        .where(Order.id == order_id, Order.status == OrderStatus.PAID)
        .values(status=OrderStatus.CANCELING, cancel_key=uuid4())
        .returning(Order.id)
    )
    session.commit()
    if claimed:
        settle_cancel(session, order_id)


def settle_cancel(session: Session, order_id: UUID) -> None:
    """취소를 요청한 주문을 마무리한다. 여러 번 불러도 돈과 재고는 한 번만 돌아온다."""
    asked = session.execute(
        update(Order)
        .where(
            Order.id == order_id,
            Order.status == OrderStatus.CANCELING,
            Payment.id == Order.payment_id,
        )
        .values(asked_at=func.now())
        .returning(Order.total, Order.cancel_key, Payment.payment_key, Payment.amount)
    ).one_or_none()
    session.commit()
    if asked is None:
        return
    try:
        toss.cancel(
            asked.payment_key,
            "구매자가 주문을 취소함",
            str(asked.cancel_key),
            # 일부 취소가 안 되는 결제 수단이 있어, 전부면 금액을 보내지 않는다
            None if asked.total == asked.amount else asked.total,
        )
    except toss.Unknown as error:
        logger.warning("취소 결과를 모름: %s (%s)", order_id, error)
        return
    except toss.Refused as error:
        session.execute(
            update(Order)
            .where(Order.id == order_id, Order.status == OrderStatus.CANCELING)
            .values(status=OrderStatus.PAID)
        )
        session.commit()
        raise HTTPException(409, error.message) from None

    canceled = session.scalar(
        update(Order)
        .where(Order.id == order_id, Order.status == OrderStatus.CANCELING)
        .values(status=OrderStatus.CANCELED)
        .returning(Order.payment_id)
    )
    if canceled is None:
        session.rollback()
        return
    lines = session.scalars(
        select(OrderLine).where(OrderLine.order_id == order_id)
    ).all()
    give_back(session, lines)
    user_id = session.scalars(
        select(Payment.user_id).where(Payment.id == canceled)
    ).one()
    record_purchase(
        session, user_id, order_id, items(lines), ActionKind.PURCHASE_CANCEL
    )
    session.commit()


def sweep(session: Session) -> int:
    """시간이 지난 재고를 돌려놓고, 결과를 모르는 결제와 취소를 다시 묻는다."""
    late = func.now() - ASK_AGAIN
    expired = session.scalars(
        select(Payment.id).where(
            Payment.status == PaymentStatus.PENDING, Payment.expires_at <= func.now()
        )
    ).all()
    confirming = session.scalars(
        select(Payment.id).where(
            Payment.status == PaymentStatus.CONFIRMING, Payment.asked_at <= late
        )
    ).all()
    canceling = session.scalars(
        select(Order.id).where(
            Order.status == OrderStatus.CANCELING,
            func.coalesce(Order.asked_at, Order.created_at) <= late,
        )
    ).all()
    session.commit()
    jobs: list[tuple[UUID, Callable[[UUID], object]]] = [
        *(
            (i, lambda i: fail(session, i, PaymentStatus.PENDING, TIMED_OUT))
            for i in expired
        ),
        *((i, lambda i: settle(session, i, again=True)) for i in confirming),
        *((i, lambda i: settle_cancel(session, i)) for i in canceling),
    ]
    for job_id, job in jobs:
        try:
            job(job_id)
        except Exception:  # 하나가 안 돼도 나머지는 정리한다
            session.rollback()
            logger.exception("정리하지 못함: %s", job_id)
    return len(jobs)
