"""키워드의 관련 상품을 찾는 규칙과, 지금 유행하는 키워드.

트렌드 화면(trend/router.py), 홈(reco/router.py), 코디 조합(outfit/compose.py)이 함께 쓴다.
시즌은 유행으로 보지 않는다(docs/tech/trend.md).
"""

from collections.abc import Collection, Iterable, Mapping
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import ColumnElement, String, and_, case, func, literal, or_, select
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.contract import Category
from app.trend.found import found
from app.trend.keywords import Keyword, load
from app.trend.models import Trend, TrendType


class Rising(NamedTuple):
    words: tuple[str, ...]  # 상품 이름에서 찾는 말
    score: int  # 0~100


class Wear(NamedTuple):
    part: Category
    words: tuple[str, ...]  # 상품 이름에서 찾는 말
    without: tuple[str, ...] = ()  # 이름에 이 말이 있으면 다른 옷이다


# 사진에서 찾은 유행(PhotoTrend)의 이름 → 상품을 찾는 법. 사진을 읽는 쪽
# (experiments/trend_looks.py)의 이름과 같아야 한다. 여기 없는 옷은 그 이름으로만 찾는다
WEARS = {
    "롱스커트": Wear(
        Category.BOTTOM, ("롱 스커트", "맥시 스커트", "미디 스커트", "롱 치마")
    ),
    "쇼트 팬츠": Wear(
        Category.BOTTOM,
        ("쇼트 팬츠", "숏 팬츠", "쇼츠", "shorts", "반바지", "버뮤다"),
    ),
    "터틀넥": Wear(Category.TOP, ("터틀넥", "목폴라")),
    "가죽 재킷": Wear(
        Category.OUTER,
        tuple(
            f"{leather} {jacket}"
            for leather in ("가죽", "레더", "leather")
            for jacket in ("재킷", "자켓", "블루종", "jacket", "blouson")
        ),
        without=("패딩", "푸퍼", "다운"),
    ),
    # "퍼 코트"로 찾으면 지퍼, 푸퍼, 점퍼가 걸린다
    "퍼 아우터": Wear(
        Category.OUTER,
        ("페이크퍼", "에코퍼", "인조퍼", "밍크"),
        without=("패딩", "푸퍼", "다운"),
    ),
    "앵클부츠": Wear(Category.SHOES, ("앵클부츠", "첼시부츠", "숏부츠")),
    "힐": Wear(Category.SHOES, ("힐", "펌프스")),
}


def named(words: Iterable[str]) -> ColumnElement[bool]:
    # ponytail: 상품명만 본다. 검색어를 띄어 쓴 조각이 모두 이름에 있으면 맞다고 본다
    # ("가죽 재킷" → "가죽 블랙 재킷"). 설명, 속성, 영어 이름은 못 찾는다.
    # 검색(#47)이 생기면 그쪽에 맡긴다
    name = func.replace(Product.name, " ", "")
    return or_(
        *(
            and_(*(name.icontains(part, autoescape=True) for part in word.split()))
            for word in words
            if word.split()
        )
    )


def worn(name: str) -> ColumnElement[bool]:
    """사진에서 찾은 유행의 관련 상품. 짧은 이름("힐")이 많아 부위도 함께 본다."""
    if (wear := WEARS.get(name)) is None:
        return named((name,))
    right = Product.attributes["category"].astext == wear.part.value
    if not wear.without:
        return and_(right, named(wear.words))
    return and_(right, named(wear.words), ~named(wear.without))


def words_of(keyword: str, listed: Iterable[Keyword]) -> tuple[str, ...]:
    """키워드의 이름과, 목록에 있으면 검색어와 상품에서만 찾는 말까지."""
    more = (word for k in listed if k.name == keyword for word in k.words + k.products)
    return (keyword, *more)


def rising(session: Session) -> dict[str, Rising]:
    """지금 유행하는 키워드. 점수가 높은 것부터다. 판정이 없으면 비어 있다."""
    trends = session.scalars(
        select(Trend)
        .where(Trend.type.in_((TrendType.STEADY, TrendType.FLASH)))
        .order_by(Trend.score.desc(), Trend.keyword.collate("C"))
    ).all()
    listed = load() + found(session) if trends else []
    return {t.keyword: Rising(words_of(t.keyword, listed), t.score) for t in trends}


def keyword_column(rising_now: Mapping[str, Rising]) -> ColumnElement[str | None]:
    """상품마다 어느 유행 키워드의 관련 상품인지. 여럿이면 점수가 가장 높은 것이다."""
    if not rising_now:
        return literal(None, String)
    return case(
        *((named(t.words), literal(keyword)) for keyword, t in rising_now.items()),
        else_=None,
    )


def keywords_of(session: Session, products: Collection[UUID]) -> dict[UUID, str]:
    """그중 유행하는 키워드의 관련 상품과 그 키워드."""
    if not (now := rising(session)):
        return {}
    keyword = keyword_column(now)
    rows = session.execute(
        select(Product.id, keyword).where(
            Product.id.in_(products), keyword.is_not(None)
        )
    )
    return {product_id: name for product_id, name in rows if name is not None}
