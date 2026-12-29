"""SNS 사진에서 찾은 트렌드와, 그 사진처럼 입는 데 쓸 상품.

1. 작년과 올해 같은 기간의 코디 게시물에서 옷마다 비중을 재고 `grew`로 유행을 가른다.
   검색도 함께 강하면(`strong`) 확신이 높은 유행으로 보고 추천에 먼저 쓴다. 검색이
   약하다고 유행에서 빼지는 않는다. 이미 가진 옷을 새로 입는 유행은 검색에 잘 안 나온다.
2. 유행하는 옷을 입은 올해 사진마다, 부위별로 닮은 상품과 닮은 정도(0~1)를 남긴다.
3. 코디 조합(app.outfit.compose)이 사진 한 장을 본보기로 삼아 한 벌을 만든다.

사진을 읽고 닮은 상품을 찾는 일은 무거운 모델이 필요해서 서버 밖
(experiments/trend_looks.py)에서 하고, 서버는 여기 저장된 결과만 읽는다. 사진, 글,
쓴 사람은 저장하지 않는다.
"""

from collections import Counter
from collections.abc import Collection, Hashable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from statistics import median
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.contract import Category
from app.trend.models import PhotoTrend, TrendLook, TrendLookProduct

# 모두 재지 않고 정한 시작값이다
MIN_YEAR = 30  # 한 해에 견줄 수 있는 게시물이 이보다 적은 수집처는 뺀다
MIN_QUERY = 3  # 두 해 모두 이만큼 나온 검색어의 게시물만 견준다
MIN_POSTS = 5  # 올해 이만큼의 게시물에 나와야 한다
YEAR = timedelta(weeks=52)  # 작년의 같은 요일
MIN_SOURCES = 2  # 이만큼의 수집처에서 모두 늘어야 한다. 한 곳만의 변화를 거른다


class Post(NamedTuple):
    """코디 게시물 하나. 여러 장면이 있으면 옷마다 나온 장면의 비율로 센다."""

    source: str
    query: str  # 찾은 검색어. 연도는 뺀다
    year: int
    views: int | None
    likes: int | None
    wears: Mapping[str, float]  # 옷 → 0~1


class Share(NamedTuple):
    before: float  # 작년 비중(0~1)
    now: float
    posts: int  # 올해 이 옷이 나온 게시물 수


def votes(posts: Sequence[Post]) -> list[float]:
    """게시물의 표(1~2). 반응이 클수록 많다.

    조회수와 좋아요는 오래될수록, 수집처가 클수록 많다. 그래서 숫자를 그대로 쓰지 않고
    같은 수집처와 같은 해 안에서의 순위로 바꾼다. 반응을 모르면 한 표다.
    """

    def ranks(values: Mapping[int, int | None], group: Hashable) -> dict[int, float]:
        known = [v for i, v in values.items() if v is not None and groups[i] == group]
        return {
            i: (sum(v < value for v in known) + sum(v == value for v in known) / 2)
            / len(known)
            for i, value in values.items()
            if value is not None and groups[i] == group
        }

    groups = {i: (post.source, post.year) for i, post in enumerate(posts)}
    found: dict[int, list[float]] = {i: [] for i in groups}
    for values in (
        {i: post.views for i, post in enumerate(posts)},
        {i: post.likes for i, post in enumerate(posts)},
    ):
        for group in set(groups.values()):
            for i, rank in ranks(values, group).items():
                found[i].append(rank)
    return [1 + (sum(r) / len(r) if r else 0.0) for r in found.values()]


def shares(posts: Sequence[Post], wear: str, year: int) -> dict[str, Share]:
    """수집처마다 작년과 올해의 비중. 같은 검색어로 찾은 글끼리 견준다.

    "데이트룩"에는 "출근룩"보다 치마가 많다. 해마다 검색어의 구성이 다르면 유행이 아니어도
    비중이 달라진다. 그래서 검색어마다 비중을 재고, 두 해에 같은 무게로 더한다. 한 해에만
    있는 검색어는 견줄 수 없어 뺀다.
    """
    groups: dict[tuple[str, str], dict[int, list[tuple[float, Post]]]] = {}
    for weight, post in zip(votes(posts), posts, strict=True):
        years = groups.setdefault((post.source, post.query), {})
        years.setdefault(post.year, []).append((weight, post))

    def share(rows: Sequence[tuple[float, Post]]) -> float:
        worn = sum(weight * post.wears.get(wear, 0.0) for weight, post in rows)
        return worn / sum(weight for weight, _ in rows)

    result = {}
    for source in sorted({post.source for post in posts}):
        pairs = [
            (years.get(year - 1, []), years.get(year, []))
            for (where, _), years in groups.items()
            if where == source
        ]
        pairs = [pair for pair in pairs if min(map(len, pair)) >= MIN_QUERY]
        counts = sum(len(b) for b, _ in pairs), sum(len(n) for _, n in pairs)
        if min(counts) < MIN_YEAR:
            continue
        # 두 해의 글이 모두 많은 검색어일수록 차이를 정확히 잰다
        sizes = [len(b) * len(n) / (len(b) + len(n)) for b, n in pairs]
        before = sum(size * share(b) for size, (b, _) in zip(sizes, pairs, strict=True))
        now = sum(size * share(n) for size, (_, n) in zip(sizes, pairs, strict=True))
        seen = sum(wear in post.wears for _, rows in pairs for _, post in rows)
        result[source] = Share(before / sum(sizes), now / sum(sizes), seen)
    return result


def grew(found: Mapping[str, Share]) -> bool:
    """유행인지. 비교한 수집처에서 모두 늘었고, 올해 충분히 나왔을 때만이다."""
    return (
        len(found) >= MIN_SOURCES
        and all(share.now > share.before for share in found.values())
        and sum(share.posts for share in found.values()) >= MIN_POSTS
    )


def change(weeks: Sequence[date], values: Sequence[float], start: date) -> float | None:
    """start부터 끝까지의 검색량이 작년 같은 주보다 몇 배인지. 견줄 수 없으면 None이다."""
    found = dict(zip(weeks, values, strict=True))
    pairs = [
        (found[week - YEAR], found[week])
        for week in weeks
        if week >= start and week - YEAR in found
    ]
    before = sum(old for old, _ in pairs)
    return sum(new for _, new in pairs) / before if before else None


def strong(changes: Mapping[str, float]) -> set[str]:
    """검색이 다른 옷보다 강한 옷. 모두 함께 줄거나 느는 해가 있어 가운데값과 견준다."""
    if not changes:
        return set()
    middle = median(changes.values())
    return {name for name, value in changes.items() if value > middle}


@dataclass(frozen=True)
class Comparison:
    """사진의 한 부위와 상품을 비교한 값. 원본 사진이나 설명은 남기지 않는다."""

    part: str
    visual: float | None = None
    delta: tuple[float, float, float] | None = None  # 상품 Lab - 사진 Lab
    length_differs: bool = False
    fit_differs: bool = False


@dataclass
class Example:
    """유행하는 옷을 입은 사진 한 장."""

    url: str  # 저장할 때 알아볼 수 없는 값으로 바꾼다
    source: str
    posted_at: datetime
    vote: float
    part: Category  # 유행하는 옷의 부위. 이 부위의 상품은 모두 유행하는 그 옷이다
    products: Mapping[UUID, float]  # 닮은 상품 → 닮은 정도(0~1)
    comparisons: Mapping[UUID, Comparison] = field(default_factory=dict)


@dataclass
class Found:
    name: str
    shares: Mapping[str, Share]
    sure: bool = False  # 검색도 함께 강한지. 검색을 모르면 False다
    examples: list[Example] = field(default_factory=list)


def digest(url: str) -> str:
    return sha256(url.encode()).hexdigest()


def save(session: Session, trends: Iterable[Found]) -> int:
    """지난 결과를 통째로 바꾼다. 유행이 아닌 것은 저장하지 않는다."""
    session.execute(delete(PhotoTrend))
    saved = 0
    used: Counter[str] = Counter()
    for trend in trends:
        if not grew(trend.shares):
            continue
        parts = trend.shares.values()
        session.add(
            PhotoTrend(
                name=trend.name,
                share_before=sum(s.before for s in parts) / len(parts),
                share_now=sum(s.now for s in parts) / len(parts),
                posts=sum(s.posts for s in parts),
                sure=trend.sure,
                judged_at=datetime.now(UTC),
            )
        )
        session.flush()
        for example in trend.examples:
            key = digest(example.url)
            used[key] += 1
            if used[key] > 1:  # 한 사진은 한 트렌드의 본보기로만 쓴다
                continue
            session.add(
                TrendLook(
                    digest=key,
                    trend=trend.name,
                    source=example.source,
                    posted_at=example.posted_at,
                    vote=example.vote,
                    part=example.part,
                )
            )
            session.flush()
            session.add_all(
                TrendLookProduct(
                    look=key,
                    product_id=product,
                    closeness=closeness,
                    comparison=asdict(example.comparisons[product])
                    if product in example.comparisons
                    else None,
                )
                for product, closeness in example.products.items()
            )
        saved += 1
    session.commit()
    return saved


class Guide(NamedTuple):
    """본보기 사진 한 장."""

    part: Category  # 유행하는 옷의 부위
    close: dict[UUID, float]  # 상품의 닮은 정도. part의 상품은 유행하는 그 옷뿐이다
    comparisons: dict[UUID, Comparison] | None = None


def examples(session: Session, pinned: Collection[UUID] = ()) -> list[Guide]:
    """본보기 사진들. 확신이 높은 유행부터, 그 안에서는 반응이 큰 사진부터다.

    고정한 상품이 있으면 그 상품과 닮은 옷이 있는 사진만 쓴다. 청바지를 고정했는데
    미니스커트 사진을 따라 하지 않게 한다.
    """
    rows = session.execute(
        select(
            TrendLook.digest,
            TrendLook.part,
            TrendLookProduct.product_id,
            TrendLookProduct.closeness,
            TrendLookProduct.comparison,
        )
        .join(TrendLookProduct, TrendLookProduct.look == TrendLook.digest)
        .join(PhotoTrend, PhotoTrend.name == TrendLook.trend)
        .order_by(PhotoTrend.sure.desc(), TrendLook.vote.desc(), TrendLook.digest)
    )
    looks: dict[str, Guide] = {}
    for key, part, product, closeness, comparison in rows:
        guide = looks.setdefault(key, Guide(Category(part), {}, {}))
        guide.close[product] = closeness
        if comparison and guide.comparisons is not None:
            if comparison.get("delta") is not None:
                comparison = {**comparison, "delta": tuple(comparison["delta"])}
            guide.comparisons[product] = Comparison(**comparison)
    return [look for look in looks.values() if all(p in look.close for p in pinned)]
