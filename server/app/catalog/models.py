from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    REAL,
    CheckConstraint,
    DateTime,
    Dialect,
    Enum,
    ForeignKey,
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
