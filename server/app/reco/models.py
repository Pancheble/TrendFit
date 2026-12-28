from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Identity,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.catalog.models import Product
from app.db import Base


class ActionKind(StrEnum):
    VIEW = "view"
    WISH = "wish"
    UNWISH = "unwish"
    CART_ADD = "cart_add"  # 장바구니에 새 줄이 생겼다
    CART_CHANGE = "cart_change"  # 담긴 줄의 수량이 바뀌었다
    CART_REMOVE = "cart_remove"
    PURCHASE = "purchase"
    PURCHASE_CANCEL = "purchase_cancel"
    SWAP = "swap"  # 칸 바꾸기
    ONLY_THIS_TIME = "only_this_time"  # 그 칸 바꾸기는 "이번만"
    AWKWARD_REVERT = "awkward_revert"  # 편집이 어색해서 되돌림. 취향이 아니다


class Action(Base):
    """행동 원본. 쌓기만 하고 고치지 않는다(DB 트리거가 UPDATE를 막는다).

    취향과 랭킹은 요청 때가 아니라 배치가 여기서 읽어 계산한다(ADR-0003).
    치수나 이메일 같은 개인 정보는 넣지 않는다.
    """

    __tablename__ = "actions"
    # dedup_key가 null인 행은 서로 겹치지 않는다
    __table_args__ = (UniqueConstraint("user_id", "dedup_key"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[ActionKind] = mapped_column(String)
    # 상품이 지워져도 기록은 남게 외래 키를 걸지 않는다
    product_id: Mapped[UUID | None]
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB)
    dedup_key: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Ranking(Base):
    """랭킹 배치의 결과. 점수가 있는 상품만 있고, 배치마다 통째로 바꾼다."""

    __tablename__ = "rankings"

    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    score: Mapped[int]


class RankingRun(Base):
    """마지막으로 랭킹을 만든 때. 한 줄이다. 기록이 없어 순위가 비어도 남는다."""

    __tablename__ = "ranking_runs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SlotPreference(Base):
    """취향 배치의 결과. 행동이 있는 사람, 칸, 속성만 있고 배치마다 통째로 바꾼다.

    직접 읽지 말고 `app.reco.preference.load`로 읽는다. 행동이 없는 칸은 인기로 채운다.
    """

    __tablename__ = "slot_preferences"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    slot: Mapped[str] = mapped_column(primary_key=True)
    attribute: Mapped[str] = mapped_column(primary_key=True)  # color, fit, ...
    value: Mapped[str] = mapped_column(primary_key=True)  # navy, slim, ...
    score: Mapped[float]  # -1(피한다)~1(고른다)
    confidence: Mapped[float]  # 0(인기 그대로)~1(그 사람 그대로)


class Forgotten(Base):
    """사용자가 지운 근거. 이때까지의 그 행동을 배치가 건너뛴다.

    행동 원본은 고치지 않는다. 이 줄을 지우면 처음부터 지운 적 없던 것과 같다.
    """

    __tablename__ = "forgotten_evidence"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # product:<상품 ID>, swap:<swap_id>, owned:<상품 ID>
    source: Mapped[str] = mapped_column(primary_key=True)
    forgotten_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Home(Base):
    """배치가 한 사람의 홈을 마지막으로 만든 때."""

    __tablename__ = "homes"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # 근거를 지우거나 되돌렸다. 새 행동이 없어도 다음 배치가 다시 만든다
    stale: Mapped[bool] = mapped_column(server_default="false")
    # 쓸 기록이 있어서 추천을 만들었다. 아니면 인기순을 보인다
    personal: Mapped[bool] = mapped_column(server_default="true")


class HomeItem(Base):
    """홈의 추천 하나와, 그 순위에 실제로 쓰인 근거."""

    __tablename__ = "home_items"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("homes.user_id", ondelete="CASCADE"), primary_key=True
    )
    tab: Mapped[str] = mapped_column(primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE")
    )
    reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    product: Mapped[Product] = relationship()


class HomeOrder(Base):
    """LLM에 한 번 물어본 기록. 점수만 쓴 순서와 비교하려고 쌓기만 한다."""

    __tablename__ = "home_orders"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    tab: Mapped[str]
    model: Mapped[str]  # 물어본 모델. llm.NAME이다
    # 같은 후보의 상품 ID를 앞에서부터. 상품이 지워져도 기록은 남는다
    score_order: Mapped[list[str]] = mapped_column(JSONB)
    # 답에서 빠진 상품은 점수 순서로 뒤에 붙였다. 실패하면 null이다
    llm_order: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))
    shown: Mapped[bool]  # LLM의 순서를 홈에 썼다. 예시의 답이면 쓰지 않는다
    error: Mapped[str | None]  # 실패한 원인. 성공이면 null이다
    # 실패해도 쓴 만큼 남는다
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    duration_ms: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
