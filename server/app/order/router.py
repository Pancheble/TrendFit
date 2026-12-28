"""장바구니. 합계는 늘 상품의 지금 가격과 재고로 다시 계산한다."""

from enum import StrEnum
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.catalog.models import Product, ProductSize, Seller
from app.contract import ProductKind
from app.db import SessionDep
from app.order.models import CartItem
from app.reco.log import record
from app.reco.models import ActionKind
from app.shop.auth import CurrentUser
from app.shop.router import errors

router = APIRouter(prefix="/me/cart", tags=["order"])

Quantity = Annotated[int, Field(ge=1, le=999)]


class CartStatus(StrEnum):
    OK = "ok"
    SOLD_OUT = "sold_out"
    SHORT = "short"  # 담은 수량보다 재고가 적다
    NO_PRICE = "no_price"  # 가격 정보가 없다


class CartLine(BaseModel):
    product_id: UUID
    size: str
    quantity: int
    selected: bool
    name: str
    brand: str | None
    image_url: str | None
    price: int | None
    stock: int  # 이 사이즈의 재고
    status: CartStatus
    amount: int  # 지금 가격 x 수량


class CartGroup(BaseModel):
    seller_name: str | None
    items: list[CartLine]
    total: int  # 이 판매자의 주문할 줄만


class Cart(BaseModel):
    """합계에는 고른 줄 중에서 살 수 있는(ok) 줄만 넣는다."""

    groups: list[CartGroup]
    count: int
    list_total: int  # 정가 기준
    discount: int
    total: int


class AddToCart(BaseModel):
    model_config = ConfigDict(extra="forbid")  # 가격 같은 값을 받지 않는다

    product_id: UUID
    size: str
    quantity: Quantity = 1


class ChangeLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: Quantity | None = None
    selected: bool | None = None


class AddLook(BaseModel):
    """코디 하나를 한 번에 담기. 담을 상품은 서버가 정한다."""

    model_config = ConfigDict(extra="forbid")  # 가격 같은 값을 받지 않는다

    sizes: dict[UUID, str]  # 상품 ID → 고른 사이즈
    skip_sold_out: bool = False


def read_cart(session: Session, user_id: UUID) -> Cart:
    rows = session.execute(
        select(CartItem, Product, ProductSize.stock, Seller.name)
        .join(Product, Product.id == CartItem.product_id)
        .join(
            ProductSize,
            (ProductSize.product_id == CartItem.product_id)
            & (ProductSize.size == CartItem.size),
        )
        .outerjoin(Seller, Seller.id == Product.seller_id)
        .where(CartItem.user_id == user_id)
        .order_by(CartItem.created_at, CartItem.product_id, ProductSize.position)
    )
    groups: dict[str | None, CartGroup] = {}
    count = list_total = total = 0
    for item, product, stock, seller_name in rows:
        if product.price is None:
            status = CartStatus.NO_PRICE
        elif stock == 0:
            status = CartStatus.SOLD_OUT
        elif stock < item.quantity:
            status = CartStatus.SHORT
        else:
            status = CartStatus.OK
        line = CartLine(
            product_id=product.id,
            size=item.size,
            quantity=item.quantity,
            selected=item.selected,
            name=product.name,
            brand=product.brand,
            image_url=product.image_url,
            price=product.price,
            stock=stock,
            status=status,
            amount=(product.price or 0) * item.quantity,
        )
        group = groups.setdefault(
            seller_name, CartGroup(seller_name=seller_name, items=[], total=0)
        )
        group.items.append(line)
        if item.selected and status is CartStatus.OK:
            count += 1
            total += line.amount
            group.total += line.amount
            list_total += (product.list_price or product.price or 0) * item.quantity
    return Cart(
        groups=list(groups.values()),
        count=count,
        list_total=list_total,
        discount=list_total - total,
        total=total,
    )


def stock_of(session: Session, product_id: UUID, size: str) -> int:
    """담을 수 있는 상품의 재고. 가격이 없는 상품은 사이즈와 상관없이 거절한다."""
    product = session.get(Product, product_id)
    if product and product.kind != ProductKind.SYNTHETIC and product.price is None:
        raise HTTPException(409, "가격 정보가 없어서 담을 수 없는 상품이에요")
    stock = session.scalar(
        select(ProductSize.stock)
        .join(Product, Product.id == ProductSize.product_id)
        .where(
            ProductSize.product_id == product_id,
            ProductSize.size == size,
            Product.kind != ProductKind.SYNTHETIC,
        )
    )
    if stock is None:
        raise HTTPException(404, "없는 상품이나 사이즈예요")
    return stock


def check_stock(quantity: int, stock: int) -> None:
    if stock == 0:
        raise HTTPException(409, "품절이에요")
    if quantity > stock:
        raise HTTPException(409, f"재고가 {stock}개라 그보다 많이 담을 수 없어요")


@router.get("", responses=errors(401))
def get_cart(user: CurrentUser, session: SessionDep) -> Cart:
    return read_cart(session, user.id)


def put_in_cart(
    session: Session, user_id: UUID, product_id: UUID, size: str, quantity: int
) -> None:
    """같은 상품과 사이즈를 다시 담으면 수량을 더한다. commit은 부르는 쪽이 한다."""
    stock = stock_of(session, product_id, size)
    statement = insert(CartItem).values(
        user_id=user_id, product_id=product_id, size=size, quantity=quantity
    )
    # 한 문장으로 더해서 동시에 담아도 수량이 사라지지 않는다
    total = session.scalar(
        statement.on_conflict_do_update(
            index_elements=["user_id", "product_id", "size"],
            set_={
                "quantity": CartItem.quantity + statement.excluded.quantity,
                "selected": True,
            },
        ).returning(CartItem.quantity)
    )
    assert total is not None
    check_stock(total, stock)  # 넘으면 commit하지 않는다
    # 담긴 수량이 이번에 담은 수량과 같으면 새로 생긴 줄이다
    record(
        session,
        user_id,
        ActionKind.CART_ADD if total == quantity else ActionKind.CART_CHANGE,
        product_id,
        size=size,
        quantity=total,
    )


def put_look_in_cart(
    session: Session, user_id: UUID, products: list[Product], body: AddLook
) -> Cart:
    """상품마다 하나씩 담는다. 하나라도 담을 수 없으면 아무것도 담지 않는다."""
    available = [p for p in products if p.buyable]
    # 가격 정보가 없는 상품이 섞이면 품절이라고만 말할 수 없다
    priced = all(p.price is not None for p in products)
    if len(available) < len(products) and not body.skip_sold_out:
        raise HTTPException(
            409,
            ("품절" if priced else "살 수 없는")
            + " 상품이 있어요. 어떻게 할지 골라 주세요",
        )
    if not available:
        raise HTTPException(
            409, "모든 상품이 품절이에요" if priced else "살 수 있는 상품이 없어요"
        )
    # 잠그는 순서를 같게 해서 동시에 담아도 교착하지 않는다
    for product in sorted(available, key=lambda p: p.id):
        size = body.sizes.get(product.id)
        if size is None:
            raise HTTPException(409, f"{product.name}의 사이즈를 골라 주세요")
        try:
            put_in_cart(session, user_id, product.id, size, 1)
        except HTTPException as error:  # commit하지 않아 앞에서 담은 것도 되돌아간다
            raise HTTPException(
                error.status_code, f"{product.name}: {error.detail}"
            ) from None
    session.commit()
    return read_cart(session, user_id)


@router.post("", responses=errors(401, 404, 409))
def add_to_cart(body: AddToCart, user: CurrentUser, session: SessionDep) -> Cart:
    """같은 상품과 사이즈를 다시 담으면 수량을 더한다."""
    put_in_cart(session, user.id, **body.model_dump())
    session.commit()
    return read_cart(session, user.id)


@router.patch("/{product_id}", responses=errors(401, 404, 409))
def change_line(
    product_id: UUID,
    size: str,
    body: ChangeLine,
    user: CurrentUser,
    session: SessionDep,
) -> Cart:
    if body.quantity is not None:
        check_stock(body.quantity, stock_of(session, product_id, size))
    # 잠그고 읽어서, 같은 요청이 동시에 두 번 와도 바뀐 것은 한 번만 남는다
    item = session.get(CartItem, (user.id, product_id, size), with_for_update=True)
    if item is None:
        raise HTTPException(404, "장바구니에 없는 상품이에요")
    if body.quantity is not None and body.quantity != item.quantity:
        item.quantity = body.quantity
        record(
            session,
            user.id,
            ActionKind.CART_CHANGE,
            product_id,
            size=size,
            quantity=body.quantity,
        )
    if body.selected is not None:
        item.selected = body.selected
    session.commit()
    return read_cart(session, user.id)


@router.delete("/{product_id}", responses=errors(401))
def remove_line(
    product_id: UUID, size: str, user: CurrentUser, session: SessionDep
) -> Cart:
    quantity = session.scalar(
        delete(CartItem)
        .where(
            CartItem.user_id == user.id,
            CartItem.product_id == product_id,
            CartItem.size == size,
        )
        .returning(CartItem.quantity)
    )
    if quantity is not None:
        record(
            session,
            user.id,
            ActionKind.CART_REMOVE,
            product_id,
            size=size,
            quantity=quantity,
        )
    session.commit()
    return read_cart(session, user.id)
