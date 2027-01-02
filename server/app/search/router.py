"""말로 찾기. 읽기(/conditions)와 찾기(/search)를 나눈다.

칩을 고치거나 더 볼 때는 고친 조건으로 찾기만 하고 다시 읽지 않는다. 그래서 고친 것이
되돌아가지 않고, LLM도 한 번만 부른다.
"""

from collections import defaultdict
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, and_, or_, select, type_coerce
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session, selectinload

from app.catalog.models import Product, ProductSize, visible
from app.catalog.router import BRANDS, ORDER, PAGE_SIZE, ProductOut, Sort
from app.contract import ProductKind
from app.db import SessionDep
from app.outfit.listen import KINDS
from app.reco.models import Ranking
from app.search import reader
from app.search.engine import Down, find, types
from app.search.reader import LONGEST, SearchConditions

router = APIRouter(prefix="/search", tags=["search"])


class ReadOut(BaseModel):
    conditions: SearchConditions
    ignored: list[str]  # 알아봤지만 조건으로 쓰지 못한 말("검정 말고")
    sample: bool  # 진짜 AI가 아니라 예시가 읽었다
    failed: bool  # 읽지 못해서 말 그대로 단어로만 찾는다


class SearchSort(StrEnum):
    RELEVANCE = "relevance"  # 찾는 말에 잘 맞는 순서. 같으면 인기순
    POPULAR = "popular"
    PRICE_ASC = "price_asc"
    DISCOUNT = "discount"
    PRICE_DESC = "price_desc"


ORDERS: dict[SearchSort, tuple[ColumnElement[Any], ...]] = {
    SearchSort.RELEVANCE: ORDER[Sort.POPULAR],
    SearchSort.POPULAR: ORDER[Sort.POPULAR],
    SearchSort.PRICE_ASC: ORDER[Sort.PRICE_ASC],
    SearchSort.DISCOUNT: ORDER[Sort.DISCOUNT],
    SearchSort.PRICE_DESC: (Product.price.desc().nulls_last(),),
}


class SearchIn(SearchConditions):
    brand: str | None = None
    in_stock: bool = False
    sort: SearchSort = SearchSort.RELEVANCE
    offset: Annotated[int, Field(ge=0, le=10_000)] = 0


class SearchOut(BaseModel):
    items: list[ProductOut]
    total: int
    real_total: int  # 그중 실제 상품. 가상 입점사 상품과 섞어 말하지 않는다
    capped: bool  # 맞는 상품이 더 있지만 앞쪽만 가져왔다
    brands: list[str]  # 브랜드 말고 다른 조건에 맞는 브랜드. BRANDS개까지
    loose: bool  # 단어(text)가 모두 든 상품이 없어서 단어를 순서에만 썼다


@router.get("/conditions")
def read_conditions(
    q: Annotated[str, Query(min_length=1, max_length=LONGEST)],
) -> ReadOut:
    reading, sample, failed = reader.read(q)
    return ReadOut(
        conditions=reading.conditions,
        ignored=list(reading.ignored),
        sample=sample,
        failed=failed,
    )


@router.get("", responses={503: {"description": "검색 엔진이 준비되지 않음"}})
def search(session: SessionDep, wanted: Annotated[SearchIn, Query()]) -> SearchOut:
    return look(session, wanted)


Liked = Callable[[Collection[UUID]], Mapping[UUID, float]]  # 상품들 → 취향 점수


def look(session: Session, wanted: SearchIn, liked: Liked | None = None) -> SearchOut:
    """liked를 주면 찾는 말에 똑같이 잘 맞는 상품끼리만 취향에 맞는 순서로 바꾼다.

    바꾸는 범위는 엔진이 준 후보 전체(engine.py의 LIMIT, 1,000개까지)다. 쪽을 나누기 전에
    모두 줄 세워서 쪽끼리 겹치거나 빠지지 않는다. 화면의 말로 찾기는 쓰지 않고, 대화로
    찾기(app/agent)만 쓴다.
    """
    try:
        hits = find(wanted, priced=wanted.in_stock, meaning=reader.embed(wanted))
    except Down:
        raise HTTPException(503, "지금은 검색할 수 없어요") from None

    category = type_coerce(Product.attributes, JSONB)["category"].astext
    # 색인은 낡았을 수 있다. 꼭 지킬 조건은 DB의 지금 값으로 다시 거른다
    rows = session.execute(
        select(Product.id, Product.kind, Product.brand, category.label("category"))
        .outerjoin(Ranking, Ranking.product_id == Product.id)
        .where(Product.id.in_(hits.scores), *required(wanted))
        .order_by(
            *ORDERS[wanted.sort],
            Product.price.is_(None),
            Product.created_at.desc(),
            Product.id,
        )
    ).all()
    brands = sorted({row.brand for row in rows if row.brand})[:BRANDS]
    if wanted.brand:
        rows = [row for row in rows if row.brand == wanted.brand]
    if wanted.sort is SearchSort.RELEVANCE:  # 점수가 같으면 위의 순서가 남는다
        rows = sorted(rows, key=lambda row: -hits.scores[row.id])
        if liked:
            rows = _by_taste(rows, hits.scores, liked([row.id for row in rows]))
    page = [row.id for row in rows[wanted.offset : wanted.offset + PAGE_SIZE]]
    products = {
        product.id: product
        for product in session.scalars(
            select(Product)
            .where(Product.id.in_(page))
            .options(selectinload(Product.sizes))
        )
    }
    return SearchOut(
        items=[ProductOut.model_validate(products[i]) for i in page if i in products],
        total=len(rows),
        real_total=sum(row.kind == ProductKind.REAL for row in rows),
        capped=hits.capped,
        brands=brands,
        loose=hits.loose,
    )


def _by_taste(
    rows: Sequence[Any], fits: Mapping[UUID, float], liked: Mapping[UUID, float]
) -> list[Any]:
    """말에 맞는 정도와 분류가 같은 상품끼리 자리를 바꾼다. 취향 점수가 같으면 그대로다.

    취향 점수는 분류가 다르면 견줄 수 없어서, 몇 번째가 바지이고 몇 번째가 가방인지는
    바꾸지 않는다.
    """
    # ponytail: 말에 맞는 점수가 모두 다르면 바뀌는 것이 없다. 지금은 종류와 속성만 세어서
    # 같은 점수가 많다. 뜻 검색(#127)을 켜면 가까운 점수를 묶어야 한다
    groups: defaultdict[tuple[float, str], list[Any]] = defaultdict(list)
    for row in rows:
        groups[fits[row.id], row.category].append(row)
    best: dict[tuple[float, str], Iterator[Any]] = {
        key: iter(sorted(group, key=lambda row: -liked.get(row.id, 0.0)))
        for key, group in groups.items()
    }
    return [next(best[fits[row.id], row.category]) for row in rows]


def required(wanted: SearchIn) -> list[ColumnElement[bool]]:
    """꼭 지킬 조건. engine.py의 필터와 같은 뜻이다."""
    attributes = type_coerce(Product.attributes, JSONB)
    category = attributes["category"].astext
    found: list[ColumnElement[bool]] = [visible()]
    kinds, categories = types(wanted)
    if kinds or categories:
        found.append(
            or_(
                category.in_(categories),
                *(
                    and_(
                        category == KINDS[kind].part,
                        Product.name.regexp_match(KINDS[kind].named),
                    )
                    for kind in wanted.kinds
                ),
            )
        )
    if wanted.colors:
        found.append(attributes[("color", "name")].astext.in_(wanted.colors))
    # 가격이 없는 상품은 견줄 수 없어서 가격 조건이 있으면 저절로 빠진다
    if wanted.min_price is not None:
        found.append(Product.price >= wanted.min_price)
    if wanted.max_price is not None:
        found.append(Product.price <= wanted.max_price)
    if wanted.in_stock:
        found += [
            Product.price.is_not(None),
            Product.sizes.any(ProductSize.stock > 0),
        ]
    return found
