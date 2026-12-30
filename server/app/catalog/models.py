import os
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    REAL,
    BigInteger,
    CheckConstraint,
    ColumnElement,
    DateTime,
    Dialect,
    Enum,
    ForeignKey,
    Identity,
    Numeric,
    String,
    TypeDecorator,
    case,
    func,
    or_,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.contract import (
    Attributes,
    Category,
    ColorName,
    ContractModel,
    Fit,
    Gender,
    Material,
    Pattern,
    ProductKind,
)
from app.db import Base

# 입어 보기의 칸이 있는 분류
TRYABLE = {
    Category.OUTER,
    Category.TOP,
    Category.BOTTOM,
    Category.DRESS,
    Category.SHOES,
    Category.BAG,
    Category.LIP,
}


def shown_kinds() -> list[ProductKind]:
    """사람에게 보이고 추천할 상품의 종류. 합성 상품은 늘 보이지 않는다."""
    if real_only():
        return [ProductKind.REAL]
    return [ProductKind.REAL, ProductKind.VIRTUAL_SELLER]


def real_only() -> bool:
    """실제 상품만 보이기로 했는지. 서버, 워커, 배치에 똑같이 넣는다.

    실제 상품이 모자라도 가상 입점사 상품으로 채우지 않는다. 가상 상품은 DB에 그대로 있다.
    """
    return os.environ.get("REAL_PRODUCTS_ONLY") == "1"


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
        # 파는 상품은 가격이 있어야 한다
        CheckConstraint(
            "kind <> 'virtual_seller' OR price IS NOT NULL", name="seller_has_price"
        ),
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
    # 판매처에 적힌 값만 쓴다. 사진이나 이름으로 짐작하지 않는다
    gender: Mapped[Gender] = mapped_column(
        Enum(
            Gender,
            name="gender",
            native_enum=False,
            create_constraint=True,
            length=10,
            values_callable=lambda genders: [gender.value for gender in genders],
        ),
        default=Gender.UNKNOWN,
        server_default=Gender.UNKNOWN.value,
    )
    name: Mapped[str]
    # 원. 지금 파는 값. 공급처에 가격이 없는 실제 상품은 null이고 살 수 없다
    price: Mapped[int | None]
    list_price: Mapped[int | None]  # 정가. price보다 크면 세일이다
    seller_id: Mapped[UUID | None] = mapped_column(ForeignKey("sellers.id"))
    brand: Mapped[str | None]
    description: Mapped[str] = mapped_column(server_default="")
    image_url: Mapped[str | None]
    # 입혀 볼 때 쓰는 사진. 대표 사진은 모델이 입고 있는 것이 많아 따로 고른다(fitting.py)
    fitting_photo: Mapped[str | None]
    detail_image_urls: Mapped[list[str]] = mapped_column(
        ARRAY(String), server_default="{}"
    )
    attributes: Mapped[Attributes] = mapped_column(AttributesJSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # 공급처에서 온 상품만. 출처별로 한 번에 내릴 때도 source를 쓴다
    source: Mapped[str | None] = mapped_column(index=True)  # sources.py의 이름
    license: Mapped[str | None]
    source_url: Mapped[str | None]
    fetched_on: Mapped[date | None]
    sizes: Mapped[list["ProductSize"]] = relationship(
        order_by="ProductSize.position", cascade="all, delete-orphan"
    )

    @property
    def stock(self) -> int:
        return sum(size.stock for size in self.sizes)

    @property
    def stock_known(self) -> bool:
        """재고를 받은 상품인지. 아니면 stock이 0이어도 품절이 아니라 모르는 것이다."""
        return bool(self.sizes)

    @property
    def buyable(self) -> bool:
        return self.price is not None and self.stock > 0

    @property
    def sold_out(self) -> bool:
        """품절인 것을 아는지. 재고를 모르는 상품은 품절도, 살 수 있는 것도 아니다."""
        return self.stock_known and self.stock == 0

    @property
    def visible(self) -> bool:
        """사람에게 보일 상품인지. 상품을 찾을 때는 아래의 visible()로 거른다."""
        return self.kind in shown_kinds()

    @hybrid_property
    def garment_photo(self) -> str | None:
        """입혀 볼 때 읽을 사진. 남의 서버에 있는 대표 사진은 바로 쓰지 않는다."""
        if self.fitting_photo or not self.image_url:
            return self.fitting_photo
        return None if self.image_url.startswith("https://") else self.image_url

    @garment_photo.inplace.expression
    @classmethod
    def _garment_photo(cls) -> ColumnElement[str | None]:
        ours = case((~cls.image_url.startswith("https://"), cls.image_url))
        return func.coalesce(cls.fitting_photo, ours)

    @property
    def tryable(self) -> bool:
        """입어 볼 수 있는지. 살 수 있는지(buyable)와는 따로다."""
        return self.attributes.category in TRYABLE and self.garment_photo is not None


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


def visible() -> ColumnElement[bool]:
    """사람에게 보일 상품을 고르는 조건. 결제 말고 상품을 찾는 곳은 모두 이것을 쓴다."""
    return Product.kind.in_(shown_kinds())


def not_sold_out() -> ColumnElement[bool]:
    """`sold_out`이 아닌 상품을 고르는 조건. 추천과 입어 보기의 후보가 함께 쓴다.

    재고를 모르는 실제 상품도 들어간다. 살 수 있다는 뜻은 아니라서, 담기와 결제는
    `buyable`로 따로 막는다.
    """
    return or_(~Product.sizes.any(), Product.sizes.any(ProductSize.stock > 0))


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


class ItemData(ContractModel):
    """공급처의 상품 하나를 우리 형식으로 정리한 것. 없는 값은 지어내지 않는다."""

    name: str
    brand: str | None = None
    description: str = ""
    category: Category
    color: ColorName | None = None
    materials: tuple[Material, ...] = ()
    fit: Fit | None = None
    pattern: Pattern | None = None
    model: str | None = None  # 제조사 모델 번호. 같은 상품인지 볼 때 쓴다
    quantity: str | None = None  # 용량
    ingredients: str | None = None  # 전성분 원문
    photo: str | None = None  # 사진 파일 이름
    photo_url: str | None = None  # 사진을 받을 주소
    detail_photos: tuple[str, ...] = ()  # 뒷면, 라벨처럼 더 보여 줄 사진 파일 이름


class ItemDataJSON(TypeDecorator[ItemData]):
    impl = JSONB(none_as_null=True)
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Dialect) -> Any:
        return None if value is None else value.model_dump(mode="json")

    def process_result_value(self, value: Any, dialect: Dialect) -> ItemData | None:
        return None if value is None else ItemData.model_validate(value)


class SourceItem(Base):
    """공급처의 상품 정보. 파이프라인이 어디까지 했는지도 여기에 남는다.

    출처마다 표가 따로다. Open Beauty Facts는 ODbL이라 다른 출처와 섞지 않는다.
    """

    __abstract__ = True

    source_id: Mapped[str] = mapped_column(primary_key=True)
    data: Mapped[ItemData | None] = mapped_column(ItemDataJSON)
    dropped: Mapped[str | None]  # 등록하지 않은 이유. 등록할 것이면 null이다
    source_url: Mapped[str]
    fetched_on: Mapped[date]
    signature: Mapped[str | None]  # 사진의 지문(photos.signature)
    photo_error: Mapped[str | None]  # 사진을 못 받은 원인. 다시 돌리면 또 받아 본다
    # 같은 상품으로 묶인 줄은 같은 상품을 가리킨다
    product_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), index=True
    )


class AboItem(SourceItem):
    __tablename__ = "abo_items"


class ObfItem(SourceItem):
    __tablename__ = "obf_items"


class RiseItem(SourceItem):
    __tablename__ = "rise_items"


class DuplicateReview(Base):
    """같은 상품인지 애매한 짝. same이 null이면 사람을 기다리는 중이다.

    사람이 정한 답은 다시 돌려도 지우지 않는다.
    """

    __tablename__ = "duplicate_reviews"

    source: Mapped[str] = mapped_column(primary_key=True)
    one: Mapped[str] = mapped_column(primary_key=True)  # source_id. one < other
    other: Mapped[str] = mapped_column(primary_key=True)
    reason: Mapped[str]
    same: Mapped[bool | None]
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
