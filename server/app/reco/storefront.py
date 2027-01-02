"""홈에서 모두에게 같은 구역. 사람마다 다른 추천은 router.py의 `/home`이 준다.

- 순서는 모두 랭킹 순서(`by_rank`)다. 기록이 없는 상품은 뒤에 새로 들어온 순서로 온다.
  화면이 "인기"라고 말해도 되는 것이 몇 개인지 `ranked`로 함께 준다.
- 뜨는 코디는 미리 묶은 코디 가운데 지금 유행하는 옷이 많이 든 것이다. 미리 묶은 코디가
  없으면(실제 상품만 있는 배포) 유행하는 상품에 맞춰 만든다. 유행은 사진에서
  찾은 것(PhotoTrend)과 검색량으로 판정한 것(Trend)을 함께 쓰고, 이름만 돌려준다.
- 내용이 없는 구역은 빈 목록이다. 화면이 숨긴다.
"""

from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping
from datetime import datetime
from typing import NamedTuple
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import ColumnElement, or_, select, type_coerce
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.catalog.audience import opposite
from app.catalog.models import Product
from app.catalog.router import ProductOut
from app.catalog.side import Side, on_side
from app.contract import BEAUTY, Category
from app.db import SessionDep
from app.outfit.compose import CannotCompose, offered, recommend
from app.outfit.listen import KINDS, Kind
from app.outfit.router import OutfitProduct, list_outfits
from app.reco.models import Ranking, RankingRun
from app.reco.router import by_rank
from app.trend.models import PhotoTrend
from app.trend.related import keywords_of, named, rising, worn

router = APIRouter(tags=["reco"])

RANKED = 6
SHORTCUTS = 9
LOOKS = 4  # 크게 하나, 작게 셋
BAND = 6  # 데스크톱 한 줄
OUTERS = 6
BEAUTIES = 7

# 화면의 priceBands(web/src/ProductList.tsx)와 같아야 한다. 양 끝을 포함한다
BANDS: tuple[tuple[int | None, int | None], ...] = (
    (None, 30_000),
    (30_001, 49_999),
    (50_000, 99_999),
    (100_000, None),
)

WINTER = (11, 12, 1, 2)
WINTER_OUTERS = (Kind.COAT, Kind.PUFFER, Kind.FLEECE)


class Way(NamedTuple):
    """종류 바로가기 후보. word는 상품 이름에 함께 있어야 하는 말이다."""

    name: str
    kind: Kind
    word: str = ""


# 앞에서부터 상품이 있는 것만 SHORTCUTS개를 보인다
WAYS = (
    Way("레더 재킷", Kind.JACKET, "레더"),
    Way("미디 스커트", Kind.SKIRT, "미디"),
    Way("와이드 슬랙스", Kind.SLACKS, "와이드"),
    Way("니트", Kind.KNIT),
    Way("틴트", Kind.TINT),
    Way("울 코트", Kind.COAT, "울"),
    Way("그레이 슬랙스", Kind.SLACKS, "그레이"),
    Way("데님 팬츠", Kind.PANTS, "데님"),
    Way("셔츠", Kind.SHIRT),
    Way("패딩", Kind.PUFFER),
    Way("후드", Kind.HOODIE),
    Way("롱 스커트", Kind.LONG_SKIRT),
)


class Shortcut(BaseModel):
    name: str
    kind: Kind
    word: str  # 비어 있으면 종류만으로 찾는다
    image_url: str


class LookTrend(BaseModel):
    name: str
    photo: bool  # 코디 사진에서 찾았다. 아니면 검색량으로 판정했다


class TrendyLook(BaseModel):
    id: UUID | None  # 지금 만든 코디는 null. 상품을 모두 고정하면 다시 나온다
    name: str
    items: list[OutfitProduct]
    total: int  # 가격을 아는 모든 상품
    trends: list[LookTrend]  # 이 코디에 든 유행하는 옷. 비어 있으면 유행이 아니다


class Picked(BaseModel):
    items: list[ProductOut]
    # 앞에서부터 이만큼은 랭킹에 든 상품이다. 나머지는 새로 들어온 순서다
    ranked: int


class Band(Picked):
    min_price: int | None
    max_price: int | None


class Outers(Picked):
    kinds: list[Kind]  # 겨울이면 코트, 패딩, 후리스. 비어 있으면 모든 아우터다


class Storefront(BaseModel):
    winter: bool  # 지금(서울) 11월~2월인지
    ranking: list[ProductOut]
    ranked_at: datetime | None  # 랭킹을 마지막으로 만든 때. 한 번도 없으면 null
    shortcuts: list[Shortcut]
    looks: list[TrendyLook]
    bands: list[Band]  # 상품이 있는 가격대만. 가격을 모르는 상품은 들지 않는다
    outers: Outers
    beauty: Picked


def now() -> datetime:
    return datetime.now(ZoneInfo("Asia/Seoul"))


def of(*categories: Category) -> ColumnElement[bool]:
    category: ColumnElement[str] = type_coerce(Product.attributes, JSONB)[
        "category"
    ].astext
    return category.in_(categories)


def of_kind(kind: Kind) -> ColumnElement[bool]:
    """검색(search/router.py)이 종류를 가르는 것과 같은 규칙이다."""
    sort = KINDS[kind]
    return of(sort.part) & Product.name.regexp_match(sort.named)


def picked(session: Session, limit: int, *filters: ColumnElement[bool]) -> Picked:
    items = by_rank(session, limit, *filters)
    known = set(
        session.scalars(
            select(Ranking.product_id).where(
                Ranking.product_id.in_([item.id for item in items])
            )
        )
    )
    return Picked(items=items, ranked=len(known))


def shortcuts(session: Session, side: Side = None) -> list[Shortcut]:
    found: list[Shortcut] = []
    for way in WAYS:
        filters = [
            of_kind(way.kind),
            Product.image_url.is_not(None),
            on_side(side),
        ]
        if way.word:
            # "겨울 코트"나 "서울"의 "울"은 아니다
            alone = rf"(^|[^가-힣]){way.word}(핏|[^가-힣]|$)"
            filters.append(Product.name.regexp_match(alone))
        for product in by_rank(session, 1, *filters):
            found.append(
                Shortcut(
                    name=way.name,
                    kind=way.kind,
                    word=way.word,
                    image_url=product.image_url or "",
                )
            )
        if len(found) == SHORTCUTS:
            break
    return found


def trends_in(
    session: Session, products: Collection[UUID]
) -> dict[UUID, list[LookTrend]]:
    """상품마다 어느 유행하는 옷인지. 같은 이름이면 사진에서 찾은 쪽을 쓴다."""
    found: defaultdict[UUID, dict[str, LookTrend]] = defaultdict(dict)
    for name in session.scalars(select(PhotoTrend.name).order_by(PhotoTrend.name)):
        for product_id in session.scalars(
            select(Product.id).where(Product.id.in_(products), worn(name))
        ):
            found[product_id][name] = LookTrend(name=name, photo=True)
    for product_id, keyword in keywords_of(session, products).items():
        found[product_id].setdefault(keyword, LookTrend(name=keyword, photo=False))
    return {product_id: [*trends.values()] for product_id, trends in found.items()}


def looks(session: Session, side: Side = None) -> list[TrendyLook]:
    """미리 묶은 코디가 있으면 그것을, 없으면 유행하는 상품에 맞춰 지금 만든다."""
    return saved_looks(session, side) or made_looks(session, side)


def saved_looks(session: Session, side: Side = None) -> list[TrendyLook]:
    """유행하는 옷이 많이 든 코디부터. 되도록 상품이 겹치지 않게 고른다."""
    outfits = [
        outfit
        for outfit in list_outfits(session)
        # 재고를 받지 않은 상품은 사이즈가 없다. 품절이 아니라 모르는 것이다
        if outfit.items
        and not any(p.sizes and p.stock == 0 for p in outfit.items)
        and not any(opposite(p.gender, side) for p in outfit.items)
    ]
    trends = trends_in(session, {p.id for outfit in outfits for p in outfit.items})
    found = [
        TrendyLook(
            id=outfit.id,
            name=outfit.name,
            items=outfit.items,
            total=outfit.total,
            trends=trends_of(outfit.items, trends),
        )
        for outfit in outfits
    ]
    found.sort(key=lambda look: -len(look.trends))
    chosen: list[TrendyLook] = []
    again: list[TrendyLook] = []
    used: set[UUID] = set()
    for look in found:
        ids = {p.id for p in look.items}
        if ids & used:
            again.append(look)
        else:
            chosen.append(look)
            used |= ids
    return [*chosen, *again][:LOOKS]


def made_looks(session: Session, side: Side = None) -> list[TrendyLook]:
    """유행마다 가장 인기 있는 상품을 하나 두고 나머지를 맞춘다.

    코디마다 다른 상품이 나오게 앞에서 쓴 것은 되도록 뺀다. 저장하지 않는다.
    """
    made: list[tuple[str, list[OutfitProduct]]] = []
    used: set[UUID] = set()
    for name, related in related_now(session):
        if len(made) == LOOKS:
            break
        # 그쪽 옷을 앞에 두면 나머지도 그쪽에 맞춰진다
        own = [Product.gender == side] if side else []
        for product in by_rank(session, 1, related, offered(), *own):
            if product.id in used:
                continue
            try:
                found = recommend(session, pinned=[product.id], seen=used)
            except CannotCompose:
                continue
            if found and len(found[0]) > 1:
                items = [OutfitProduct.model_validate(p) for p in found[0]]
                # 유행하는 상품을 앞에 둔다
                items.sort(key=lambda p: p.id != product.id)
                made.append((name, items))
                used |= {p.id for p in items}
    trends = trends_in(session, used)
    return [
        TrendyLook(
            id=None,
            name=f"{name} 코디",
            items=items,
            total=sum(p.price or 0 for p in items),
            trends=trends_of(items, trends),
        )
        for name, items in made
    ]


def related_now(session: Session) -> Iterator[tuple[str, ColumnElement[bool]]]:
    """지금 유행하는 옷의 이름과 그 관련 상품. 사진에서 많이 늘어난 것부터다."""
    grown = PhotoTrend.share_now - PhotoTrend.share_before
    names = session.scalars(
        select(PhotoTrend.name).order_by(grown.desc(), PhotoTrend.name)
    ).all()
    for name in names:
        yield name, worn(name)
    for keyword, trend in rising(session).items():
        if keyword not in names:
            yield keyword, named(trend.words)


def trends_of(
    items: Iterable[OutfitProduct], trends: Mapping[UUID, list[LookTrend]]
) -> list[LookTrend]:
    return [*{t.name: t for p in items for t in trends.get(p.id, ())}.values()]


def bands(session: Session, side: Side = None) -> list[Band]:
    found = []
    for low, high in BANDS:
        limits = [Product.price.is_not(None), on_side(side)]
        if low is not None:
            limits.append(Product.price >= low)
        if high is not None:
            limits.append(Product.price <= high)
        some = picked(session, BAND, *limits)
        if some.items:
            found.append(Band(**some.model_dump(), min_price=low, max_price=high))
    return found


def outers(session: Session, winter: bool, side: Side = None) -> Outers:
    if winter:
        some = picked(session, OUTERS, or_(*map(of_kind, WINTER_OUTERS)), on_side(side))
        if some.items:
            return Outers(**some.model_dump(), kinds=list(WINTER_OUTERS))
    some = picked(session, OUTERS, of(Category.OUTER), on_side(side))
    return Outers(**some.model_dump(), kinds=[])


@router.get("/home/storefront")
def get_storefront(session: SessionDep, clothes_for: Side = None) -> Storefront:
    run = session.get(RankingRun, 1)
    winter = now().month in WINTER
    return Storefront(
        winter=winter,
        ranking=by_rank(
            session,
            RANKED,
            Product.id.in_(select(Ranking.product_id)),
            on_side(clothes_for),
        ),
        ranked_at=run.computed_at if run else None,
        shortcuts=shortcuts(session, clothes_for),
        looks=looks(session, clothes_for),
        bands=bands(session, clothes_for),
        outers=outers(session, winter, clothes_for),
        beauty=picked(session, BEAUTIES, of(*BEAUTY)),
    )
