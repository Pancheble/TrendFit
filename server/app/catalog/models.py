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
from sqlalchemy.orm import Mapped, mapped_column

from app.contract import Attributes, ProductKind
from app.db import Base


class AttributesJSON(TypeDecorator[Attributes]):
    """공통 속성을 JSONB에 둔다. 쓸 때와 읽을 때 모두 계약으로 검증한다."""

    impl = JSONB
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Dialect) -> Any:
        return Attributes.model_validate(value).model_dump(mode="json")

    def process_result_value(self, value: Any, dialect: Dialect) -> Attributes:
        return Attributes.model_validate(value)


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (CheckConstraint("price > 0", name="price_positive"),)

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
    price: Mapped[int]  # 원
    attributes: Mapped[Attributes] = mapped_column(AttributesJSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ProductEmbedding(Base):
    """임베딩 자리. 모델을 아직 정하지 않아 차원을 고정하지 않는다."""

    __tablename__ = "product_embeddings"

    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    model: Mapped[str] = mapped_column(primary_key=True)
    vector: Mapped[list[float]] = mapped_column(ARRAY(REAL))
