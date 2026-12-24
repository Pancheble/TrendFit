from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    REAL,
    BigInteger,
    CheckConstraint,
    DateTime,
    Dialect,
    Enum,
    ForeignKey,
    Identity,
    Numeric,
    String,
    TypeDecorator,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.contract import Attributes, ContractModel, ProductKind
from app.db import Base


class AttributesJSON(TypeDecorator[Attributes]):
    """공통 속성을 JSONB에 둔다. 쓸 때와 읽을 때 모두 계약으로 검증한다."""

    impl = JSONB
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Dialect) -> Any:
        return Attributes.model_validate(value).model_dump(mode="json")

    def process_result_value(self, value: Any, dialect: Dialect) -> Attributes:
        return Attributes.model_validate(value)


class Measurements(ContractModel):
    """옷을 평평하게 놓고 잰 실측(cm). 가슴·허리·엉덩이·허벅지는 단면이다.

    해당 없는 부위는 null이다.
    """

    length: float | None = None  # 총장
    shoulder: float | None = None  # 어깨너비
    chest: float | None = None  # 가슴단면
    sleeve: float | None = None  # 소매길이
    waist: float | None = None  # 허리단면
    hip: float | None = None  # 엉덩이단면
    thigh: float | None = None  # 허벅지단면
    rise: float | None = None  # 밑위


class MeasurementsJSON(TypeDecorator[Measurements]):
    """실측을 JSONB에 둔다. 실측이 없으면 SQL NULL이다."""

    impl = JSONB(none_as_null=True)
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Dialect) -> Any:
        if value is None:
            return None
        return Measurements.model_validate(value).model_dump(mode="json")

    def process_result_value(self, value: Any, dialect: Dialect) -> Measurements | None:
        return None if value is None else Measurements.model_validate(value)


class Seller(Base):
    __tablename__ = "sellers"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(unique=True)


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("price > 0", name="price_positive"),
        CheckConstraint("list_price >= price", name="list_price_not_below_price"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    # 기본값을 두지 않는다. 출처를 빠뜨리면 저장되지 않는다
    kind: Mapped[ProductKind] = mapped_column(
        Enum(
            ProductKind,
            name="kind",
            native_enum=False,
            create_constraint=True,
            length=20,
            values_callable=lambda kinds: [kind.value for kind in kinds],
        )
    )
    name: Mapped[str]
    price: Mapped[int]  # 원. 지금 파는 값
    list_price: Mapped[int | None]  # 정가. price보다 크면 세일이다
    seller_id: Mapped[UUID | None] = mapped_column(ForeignKey("sellers.id"))
    brand: Mapped[str | None]
    description: Mapped[str] = mapped_column(server_default="")
    image_url: Mapped[str | None]
    attributes: Mapped[Attributes] = mapped_column(AttributesJSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    sizes: Mapped[list["ProductSize"]] = relationship(
        order_by="ProductSize.position", cascade="all, delete-orphan"
    )

    @property
    def stock(self) -> int:
        return sum(size.stock for size in self.sizes)


class ProductSize(Base):
    """사이즈별 재고와 실측. 화장품처럼 사이즈가 없는 상품도 한 줄을 갖는다."""

    __tablename__ = "product_sizes"
    __table_args__ = (CheckConstraint("stock >= 0", name="stock_not_negative"),)

    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    size: Mapped[str] = mapped_column(primary_key=True)
    position: Mapped[int]  # 작은 사이즈부터
    stock: Mapped[int]
    measurements: Mapped[Measurements | None] = mapped_column(MeasurementsJSON)


class ProductEmbedding(Base):
    """임베딩 자리. 모델을 아직 정하지 않아 차원을 고정하지 않는다."""

    __tablename__ = "product_embeddings"

    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    model: Mapped[str] = mapped_column(primary_key=True)
    vector: Mapped[list[float]] = mapped_column(ARRAY(REAL))


class TagSource(StrEnum):
    IMAGE = "image"
    TEXT = "text"  # 상품명과 설명


class ReviewReason(StrEnum):
    CONFLICT = "conflict"  # 사진과 설명이 다르다
    LOW_CONFIDENCE = "low_confidence"


class TagRun(Base):
    """상품 하나를 한 번 태깅한 기록. 상품의 지금 상태는 마지막 줄이다."""

    __tablename__ = "tag_runs"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    tagger: Mapped[str]  # 태깅한 모델. tagger.NAME이다
    fingerprint: Mapped[str]  # 태깅한 내용. 같으면 다시 부르지 않는다
    error: Mapped[str | None]  # 실패한 원인. 성공이면 null이다
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))  # 실패해도 쓴 만큼 남는다
    duration_ms: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ProductTag(Base):
    """출처마다 읽은 속성 값. 상품 속성에 쓰지 않은 값도 남긴다."""

    __tablename__ = "product_tags"

    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    attribute: Mapped[str] = mapped_column(primary_key=True)
    source: Mapped[TagSource] = mapped_column(String, primary_key=True)
    value: Mapped[str | list[str]] = mapped_column(JSONB)
    confidence: Mapped[float]
    applied: Mapped[bool]  # 이 값으로 상품 속성을 채웠다


class TagReview(Base):
    """사람이 볼 속성. resolved_at이 null이면 기다리는 중이다.

    고친 값은 다시 태깅해도 지우지 않고 늘 먼저 쓴다.
    """

    __tablename__ = "tag_reviews"

    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    attribute: Mapped[str] = mapped_column(primary_key=True)
    reason: Mapped[ReviewReason] = mapped_column(String)
    # 사람이 정한 값. 비우기로 했으면 null이다
    value: Mapped[str | list[str] | None] = mapped_column(JSONB(none_as_null=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
