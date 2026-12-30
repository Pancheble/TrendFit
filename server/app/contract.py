"""모든 모듈이 함께 쓰는 계약: 상품 ID + 공통 속성 + 임베딩.

상품, 트렌드 특징, 검색 질의, 생성 이미지 특징이 모두 이 형식으로 바뀐다.
값을 더하거나 바꾸면 화면용 타입도 다시 만든다(AGENTS.md의 "검사와 테스트").
"""

from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ProductKind(StrEnum):
    """상품의 출처. 세 종류의 수를 섞어 말하지 않는다(GLOSSARY.md)."""

    REAL = "real"  # 실제 상품
    VIRTUAL_SELLER = "virtual_seller"  # 가상 입점사 상품
    SYNTHETIC = "synthetic"  # 합성 상품. 부하 시험에만 쓰고 화면에 내보내지 않는다


class Category(StrEnum):
    OUTER = "outer"
    TOP = "top"
    BOTTOM = "bottom"
    DRESS = "dress"
    SHOES = "shoes"
    BAG = "bag"
    HAT = "hat"
    LIP = "lip"
    SKINCARE = "skincare"
    HAIRCARE = "haircare"


class ColorName(StrEnum):
    BLACK = "black"
    WHITE = "white"
    GRAY = "gray"
    BEIGE = "beige"
    BROWN = "brown"
    KHAKI = "khaki"
    NAVY = "navy"
    BLUE = "blue"
    GREEN = "green"
    YELLOW = "yellow"
    ORANGE = "orange"
    RED = "red"
    PINK = "pink"
    PURPLE = "purple"


class Fit(StrEnum):
    SLIM = "slim"
    REGULAR = "regular"
    OVERSIZED = "oversized"


class Pattern(StrEnum):
    SOLID = "solid"
    STRIPE = "stripe"
    CHECK = "check"
    DOT = "dot"
    FLORAL = "floral"
    GRAPHIC = "graphic"


class Length(StrEnum):
    SHORT = "short"
    REGULAR = "regular"
    LONG = "long"


class Material(StrEnum):
    COTTON = "cotton"
    LINEN = "linen"
    WOOL = "wool"
    DENIM = "denim"
    LEATHER = "leather"
    FAUX_LEATHER = "faux_leather"
    POLYESTER = "polyester"
    NYLON = "nylon"
    FLEECE = "fleece"


class Mood(StrEnum):
    MINIMAL = "minimal"
    CASUAL = "casual"
    STREET = "street"
    FORMAL = "formal"
    ROMANTIC = "romantic"
    SPORTY = "sporty"
    VINTAGE = "vintage"


class SkinType(StrEnum):
    """직접 고른 피부 타입. 화장품 순서를 정할 때만 쓰고 상품을 빼지 않는다.

    상품의 속성은 아니고, 회원 정보(shop)와 화장품 추천(cosmetics)이 함께 쓴다.
    """

    DRY = "dry"
    OILY = "oily"
    COMBINATION = "combination"
    SENSITIVE = "sensitive"


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Gender(StrEnum):
    """누구에게 파는 상품인지. 확인하지 못했으면 공용이 아니라 unknown이다.

    속성(Attributes)이 아니라 상품의 칸이다. 취향과 유행을 셀 때 섞이지 않게 한다.
    """

    MALE = "male"
    FEMALE = "female"
    UNISEX = "unisex"
    UNKNOWN = "unknown"


class Color(ContractModel):
    """대표 색. 이름은 필터에, Lab은 색 사이의 거리 계산에 쓴다."""

    name: ColorName
    l: Annotated[float, Field(ge=0, le=100)]
    a: Annotated[float, Field(ge=-128, le=127)]
    b: Annotated[float, Field(ge=-128, le=127)]


class Attributes(ContractModel):
    """공통 속성. 모르거나 해당 없는 값은 추측하지 않고 null이나 빈 목록으로 둔다."""

    category: Category
    color: Color | None = None
    fit: Fit | None = None
    pattern: Pattern | None = None
    length: Length | None = None
    materials: tuple[Material, ...] = ()
    moods: tuple[Mood, ...] = ()


class Embedding(ContractModel):
    """모델이 다르면 벡터를 서로 비교할 수 없어서 모델 이름을 늘 함께 둔다."""

    model: Annotated[str, Field(min_length=1)]
    vector: Annotated[tuple[float, ...], Field(min_length=1)]


class StyleItem(ContractModel):
    """모듈끼리 주고받는 형식. 임베딩은 만들기 전이면 비어 있다."""

    product_id: UUID
    attributes: Attributes
    embeddings: tuple[Embedding, ...] = ()
