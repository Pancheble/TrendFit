"""행동을 남기는 곳. 다른 모듈은 이 함수들만 부른다.

부른 쪽의 트랜잭션에 함께 쌓고 commit은 부른 쪽이 한다. 기록이 실패하면
savepoint까지만 되돌려서 본래 작업(찜, 장바구니, 주문)은 그대로 된다.
"""

import logging
from collections.abc import Iterable
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.reco.models import Action, ActionKind

logger = logging.getLogger(__name__)


def record(
    session: Session,
    user_id: UUID,
    kind: ActionKind,
    product_id: UUID | None = None,
    dedup_key: str | None = None,
    **detail: Any,
) -> bool:
    """남겼으면(이미 있던 것도) True, 실패했으면 False다."""
    # 본래 작업의 오류는 삼키지 않게 try 밖에서 먼저 보낸다
    session.flush()
    try:
        with session.begin_nested():
            session.execute(
                insert(Action)
                .values(
                    user_id=user_id,
                    kind=kind,
                    product_id=product_id,
                    dedup_key=dedup_key,
                    detail=detail,
                )
                .on_conflict_do_nothing(
                    index_elements=[Action.user_id, Action.dedup_key]
                )
            )
    except Exception:
        logger.exception("행동 기록 실패: %s", kind)
        return False
    return True


class ViewFrom(StrEnum):
    """상품을 누른 화면."""

    HOME_POPULAR = "home_popular"  # 홈 위쪽, 모두에게 같은 구역
    HOME = "home"  # 홈 아래쪽, 내 추천
    SEARCH = "search"
    CHAT = "chat"
    LIST = "list"  # 카테고리, 신상품, 세일, 브랜드 목록
    RANKING = "ranking"
    TREND = "trend"
    OUTFIT = "outfit"  # 저장한 코디와 코디 만들기
    TRYON = "tryon"
    COSMETICS = "cosmetics"
    WISHLIST = "wishlist"


def record_view(
    session: Session,
    user_id: UUID,
    product_id: UUID,
    source: ViewFrom | None = None,
    position: int | None = None,
) -> None:
    """같은 상품은 하루(UTC)에 누른 화면마다 한 번만 남긴다. commit까지 한다.

    position은 그 목록에서 몇 번째였는지(1부터)다. 랭킹과 취향은 한 사람이 본 상품을
    몇 줄이든 한 번으로 세므로, 화면마다 남겨도 점수는 같다.
    """
    key = f"view:{product_id}:{datetime.now(UTC).date()}"
    detail: dict[str, Any] = {}
    if source:
        key += f":{source}"
        detail["from"] = source
        if position:
            detail["position"] = position
    record(session, user_id, ActionKind.VIEW, product_id, dedup_key=key, **detail)
    try:
        session.commit()
    except Exception:
        session.rollback()
        logger.exception("행동 기록 실패: view")


def record_purchase(
    session: Session,
    user_id: UUID,
    order_id: UUID,
    lines: Iterable[tuple[UUID, str, int]],
    kind: Literal[ActionKind.PURCHASE, ActionKind.PURCHASE_CANCEL] = (
        ActionKind.PURCHASE
    ),
) -> None:
    """주문의 줄(상품, 사이즈, 수량)마다 남긴다. 취소는 kind만 바꿔 부른다."""
    for product_id, size, quantity in lines:
        record(
            session,
            user_id,
            kind,
            product_id,
            dedup_key=f"{kind}:{order_id}:{product_id}:{size}",
            order_id=str(order_id),
            size=size,
            quantity=quantity,
        )


class Slot(StrEnum):
    """입어 보기의 칸."""

    OUTER = "outer"
    TOP = "top"
    BOTTOM = "bottom"
    DRESS = "dress"
    SHOES = "shoes"
    BAG = "bag"
    HAIR = "hair"
    LIP = "lip"


class Swap(BaseModel):
    """칸 하나를 바꾼 것. 값은 상품 ID나 헤어 스타일 이름처럼 칸에 든 것의 식별자다."""

    model_config = ConfigDict(extra="forbid")

    swap_id: UUID  # 화면이 만든다. 같은 요청이 다시 와도 한 번만 남는다
    slot: Slot
    before: str | None  # 비어 있던 칸이면 null
    after: str
    kept: dict[Slot, str]  # 그대로 남은 칸
    # 그 칸을 본 뒤 바꾸기까지. 모르거나 자리를 비운 것 같으면 null이다(화면이 잰다)
    elapsed_ms: int | None = None


def sold_out(session: Session, value: str) -> bool:
    """파는 상품의 사이즈 재고가 모두 0이다. 상품이 아니면(내 옷, 헤어) False다."""
    try:
        product = session.get(Product, UUID(value))
    except ValueError:
        return False
    if product is None or product.price is None or not product.sizes:
        return False
    return product.stock == 0


def record_swap(session: Session, user_id: UUID, swap: Swap) -> None:
    detail = swap.model_dump(mode="json")
    if swap.elapsed_ms is None:
        del detail["elapsed_ms"]
    # 버린 것이 그때 품절이었으면 싫어서 바꾼 것인지 알 수 없다
    if swap.before is not None and sold_out(session, swap.before):
        detail["before_sold_out"] = True
    record(
        session,
        user_id,
        ActionKind.SWAP,
        dedup_key=f"{ActionKind.SWAP}:{swap.swap_id}",
        **detail,
    )


def mark_swap(
    session: Session,
    user_id: UUID,
    swap_id: UUID,
    kind: Literal[ActionKind.ONLY_THIS_TIME, ActionKind.AWKWARD_REVERT],
) -> bool:
    """원본을 고치지 않고, 그 칸 바꾸기를 가리키는 표시를 하나 더 쌓는다."""
    return record(
        session,
        user_id,
        kind,
        dedup_key=f"{kind}:{swap_id}",
        swap_id=str(swap_id),
    )
