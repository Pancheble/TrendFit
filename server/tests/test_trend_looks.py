"""사진에서 찾은 트렌드(app.trend.looks)와, 그 사진을 본보기로 삼는 코디."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from test_compose import compose, put

from app.catalog.models import Product
from app.contract import Category
from app.trend.looks import (
    Comparison,
    Example,
    Found,
    Post,
    Share,
    change,
    examples,
    grew,
    save,
    shares,
    strong,
    votes,
)
from app.trend.models import PhotoTrend, TrendLook, TrendLookProduct

UP = {"YouTube": Share(0.0, 0.1, 3), "Instagram": Share(0.05, 0.2, 4)}


def post(
    source: str,
    year: int,
    *wears: str,
    views: int | None = None,
    query: str = "겨울 코디",
) -> Post:
    return Post(source, query, year, views, None, {wear: 1.0 for wear in wears})


def example(products: dict[UUID, float], vote: float = 1.0) -> Example:
    posted = datetime(2026, 12, 1, tzinfo=UTC)
    url = f"https://example.com/{uuid4()}"
    return Example(url, "YouTube", posted, vote, Category.BOTTOM, products)


# ---------- 판정 ----------
def test_반응은_같은_수집처와_같은_해_안의_순위로만_표를_더한다() -> None:
    posts = [
        post("YouTube", 2025, views=9_000_000),
        post("YouTube", 2025, views=1_000_000),
        post("YouTube", 2026, views=200),
        post("YouTube", 2026, views=100),
        post("Instagram", 2026),
    ]
    old_top, old_low, new_top, new_low, unknown = votes(posts)
    # 작년 글의 조회수가 훨씬 많아도 올해 글과 같은 표를 받는다
    assert old_top == new_top > old_low == new_low > unknown == 1
    assert max(votes(posts)) <= 2


def test_비중은_수집처마다_작년과_올해를_견준다() -> None:
    posts = [
        *[post("YouTube", 2025), post("YouTube", 2025, "미니스커트")] * 15,
        *[post("YouTube", 2026, "미니스커트")] * 30,
        # 작년 글이 모자라 견주지 않는다
        *[post("Instagram", 2025)] * 29,
        *[post("Instagram", 2026, "미니스커트")] * 30,
    ]
    assert shares(posts, "미니스커트", 2026) == {"YouTube": Share(0.5, 1.0, 30)}


def test_검색어의_구성만_달라졌으면_늘어난_것이_아니다() -> None:
    def year(when: int, date: int, work: int) -> list[Post]:
        # 데이트룩은 늘 절반, 출근룩은 늘 0이다
        return [
            *[post("YouTube", when, "미니스커트", query="데이트룩")] * (date // 2),
            *[post("YouTube", when, query="데이트룩")] * (date // 2),
            *[post("YouTube", when, query="출근룩")] * work,
        ]

    posts = year(2025, date=10, work=30) + year(2026, date=30, work=10)
    # 올해에만 있는 검색어는 견줄 수 없다
    posts += [post("YouTube", 2026, "미니스커트", query="연말룩")] * 30
    share = shares(posts, "미니스커트", 2026)["YouTube"]
    assert share.before == share.now == 0.25
    assert share.posts == 15


def test_모든_수집처에서_늘고_충분히_나와야_유행이다() -> None:
    assert grew(UP)
    assert not grew({**UP, "TikTok": Share(0.3, 0.2, 9)})  # 한 곳에서 줄었다
    assert not grew({"YouTube": Share(0.0, 0.5, 50)})  # 한 곳뿐이다
    few = {"YouTube": Share(0.0, 0.1, 2), "Instagram": Share(0.0, 0.1, 2)}
    assert not grew(few)
    assert not grew({})


def test_검색은_작년_같은_주와_견주고_모두_함께_줄어든_만큼은_뺀다() -> None:
    weeks = [date(2025, 11, 3) + timedelta(weeks=i) for i in range(60)]
    # 작년 11~12월은 10, 그 사이는 90, 올해 11~12월은 8이다
    values = [10.0] * 8 + [90.0] * 44 + [8.0] * 8
    assert change(weeks, values, date(2026, 11, 1)) == 0.8
    assert change(weeks[52:], values[52:], date(2026, 11, 1)) is None  # 작년이 없다
    # 셋 다 줄었지만 덜 줄어든 것은 강한 것이다
    assert strong({"미니스커트": 0.8, "코트": 0.5, "패딩": 0.4}) == {"미니스커트"}
    assert strong({}) == set()


# ---------- 저장 ----------
def test_유행이_아니면_저장하지_않고_다시_저장하면_지난_것은_사라진다(
    session: Session,
) -> None:
    skirt = put(session, "bottom")
    down = {source: Share(0.3, 0.1, 9) for source in UP}
    looks = [example({skirt: 1.0})]
    assert (
        save(session, [Found("미니스커트", UP, examples=looks), Found("코트", down)])
        == 1
    )
    assert session.scalars(select(PhotoTrend.name)).all() == ["미니스커트"]
    # 주소에는 쓴 사람이 들어 있을 수 있어 그대로 두지 않는다
    assert "example" not in session.scalars(select(TrendLook.digest)).one()
    assert save(session, []) == 0
    for table in (PhotoTrend, TrendLook, TrendLookProduct):
        assert session.scalar(select(func.count()).select_from(table)) == 0


def test_상품이_지워지면_닮은_상품에서도_빠진다(session: Session) -> None:
    skirt = put(session, "bottom")
    save(session, [Found("미니스커트", UP, examples=[example({skirt: 1.0})])])
    session.execute(delete(Product).where(Product.id == skirt))
    session.commit()
    assert session.scalars(select(TrendLookProduct)).all() == []


# ---------- 코디 ----------
def closet(session: Session, sets: int) -> dict[str, list[UUID]]:
    return {
        part: [put(session, part, price=10_000 + i) for i in range(sets)]
        for part in ("top", "bottom", "shoes")
    }


def test_코디_한_벌은_사진_한_장을_따라_입는다(
    client: TestClient, session: Session
) -> None:
    made = closet(session, 8)
    # 사진이 없으면 가장 싼 0번부터 고른다
    first = compose(client).json()[0]
    assert {p["id"] for p in first["items"]} == {str(v[0]) for v in made.values()}
    photos = [example({v[i]: 1.0 for v in made.values()}, vote=i) for i in (6, 7)]
    save(session, [Found("미니스커트", UP, examples=photos)])
    looks = [{p["id"] for p in look["items"]} for look in compose(client).json()]
    assert len(looks) == 5
    # 두 사진이 섞이지 않고 한 벌씩 나온다
    for i in (6, 7):
        assert {str(v[i]) for v in made.values()} in looks[:2]


def test_품절과_예산은_사진보다_먼저다(client: TestClient, session: Session) -> None:
    made = closet(session, 2)
    gone = put(session, "bottom", stock=0)
    dear = put(session, "shoes", price=900_000)
    save(session, [Found("미니스커트", UP, examples=[example({gone: 1.0, dear: 1.0})])])
    looks = compose(client, budget=100_000).json()
    shown = {p["id"] for look in looks for p in look["items"]}
    assert shown and not shown & {str(gone), str(dear)}
    assert shown <= {str(p) for ids in made.values() for p in ids}


def test_고정한_상품이_사진과_다르면_그_사진을_따르지_않는다(
    client: TestClient, session: Session
) -> None:
    made = closet(session, 3)
    jeans, skirt = made["bottom"][0], made["bottom"][2]
    boots = made["shoes"][2]
    save(
        session, [Found("미니스커트", UP, examples=[example({skirt: 1.0, boots: 1.0})])]
    )

    def shoes(pinned: UUID) -> str:
        look = compose(client, pinned).json()[0]
        return str(look["items"][-1]["id"])

    assert shoes(skirt) == str(boots)
    assert shoes(jeans) != str(boots)


def test_취향이_낮아도_유행하는_옷은_넣는다(
    client: TestClient, session: Session
) -> None:
    made = closet(session, 6)
    # 닮은 정도가 0이라 점수로는 다른 하의에 밀리는 옷이다
    skirts = [put(session, "bottom", price=50_000 + i) for i in range(2)]
    photos = [example({s: 0.0 for s in skirts}, vote=v) for v in (1, 2)]
    save(session, [Found("미니스커트", UP, examples=photos)])
    looks = [{p["id"] for p in look["items"]} for look in compose(client).json()]
    assert len(looks) == 5
    # 사진이 두 장이라 두 벌에 하나씩 들어가고 나머지는 전과 같다
    for skirt in skirts:
        assert sum(str(skirt) in look for look in looks) == 1
    # 예산이 모자라면 유행하는 옷을 빼고라도 코디를 만든다
    cheap = compose(client, budget=40_000).json()
    shown = {p["id"] for look in cheap for p in look["items"]}
    assert shown and shown <= {str(p) for ids in made.values() for p in ids}


def test_검색도_강한_유행을_먼저_쓴다(client: TestClient, session: Session) -> None:
    made = closet(session, 8)
    skirt, trousers = made["bottom"][6], made["bottom"][7]
    # 반응은 바지 사진이 더 크지만 치마는 검색도 강하다
    trends = [
        Found("와이드 팬츠", UP, False, [example({trousers: 1.0}, vote=2)]),
        Found("미니스커트", UP, True, [example({skirt: 1.0}, vote=1)]),
    ]
    save(session, trends)
    first, second = examples(session)
    assert (list(first.close), list(second.close)) == ([skirt], [trousers])
    # 검색이 약해도 유행에서 빼지는 않는다
    shown = {p["id"] for look in compose(client).json() for p in look["items"]}
    assert {str(skirt), str(trousers)} <= shown


def test_사진의_신발_후보와_이미지_점수를_저장하고_추천에_쓴다(
    client: TestClient, session: Session
) -> None:
    made = closet(session, 3)
    skirt = made["bottom"][1]
    boots, other, sandals = made["shoes"]
    photo = example({skirt: 1.0, boots: 0.7, other: 1.0})
    photo.comparisons = {
        skirt: Comparison("bottom", 0.4, (0.0, 0.0, 0.0)),
        boots: Comparison("shoes", 0.6, (0.0, 0.0, 0.0)),
        other: Comparison("shoes", 0.2, (0.0, 0.0, 0.0), fit_differs=True),
    }
    save(session, [Found("미니스커트", UP, examples=[photo])])
    guide = examples(session)[0]
    assert guide.comparisons and guide.comparisons[boots].visual == 0.6
    first = {p["id"] for p in compose(client).json()[0]["items"]}
    assert str(boots) in first and str(skirt) in first and str(sandals) not in first


def test_완성된_코디의_색_배치를_다시_비교한다() -> None:
    from app.outfit.compose import Item, search

    top, first, second = UUID(int=1), UUID(int=2), UUID(int=3)
    parts = {
        Category.TOP: [Item(top, Category.TOP, 1, None, 1.0)],
        Category.BOTTOM: [
            Item(first, Category.BOTTOM, 1, None, 1.0),
            Item(second, Category.BOTTOM, 1, None, 0.99),
        ],
    }
    matches = {
        top: Comparison("top", delta=(0.0, 0.0, 0.0)),
        first: Comparison("bottom", delta=(60.0, 0.0, 0.0)),
        second: Comparison("bottom", delta=(1.0, 0.0, 0.0)),
    }
    assert search((), parts).items[-1].id == first
    assert search((), parts, comparisons=matches).items[-1].id == second
