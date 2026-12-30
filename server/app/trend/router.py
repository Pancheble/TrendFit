"""트렌드 API. 모두에게 같은 값이라 로그인이 필요 없다."""

from datetime import date, datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select

from app.catalog.router import ProductOut
from app.db import SessionDep
from app.reco.router import by_rank
from app.shop.router import errors
from app.trend import datalab
from app.trend.batch import count_call
from app.trend.found import found
from app.trend.judge import YEAR, without_season
from app.trend.keywords import load
from app.trend.models import PhotoTrend, Trend, TrendType
from app.trend.related import named, words_of, worn

router = APIRouter(prefix="/trends", tags=["trend"])

# 그래프는 볼 때마다 데이터랩에 묻는다. 한 달 한도 50,000번에서 하루 배치 몫을 남긴다.
# 다시 물은 것까지 데이터랩에 보낸 수로 센다. 배치가 보낸 것도 같은 줄에 세어서,
# 그래프는 그날 배치가 쓰고 남은 만큼만 보낸다. 배치는 이 한도로 막지 않는다
GRAPH_LIMIT = 1_000
GRAPH_WEEKS = 104
RELATED = 10  # 키워드마다 보이는 관련 상품. 데스크톱 두 줄


class TrendOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    keyword: str
    type: TrendType
    score: int  # 0~100
    reason: str
    # 작년 같은 때보다 늘어난 비율(%). 작년에 거의 찾지 않던 말이면 null
    year_on_year: int | None
    week: date  # 판정에 쓴 마지막 주의 첫날
    judged_at: datetime


class TrendItem(TrendOut):
    products: list[ProductOut]  # 이름이 키워드나 검색어에 맞는 상품. 인기순


class PhotoTrendItem(BaseModel):
    """SNS 코디 사진에서 작년보다 많이 입은 옷. 사진과 게시물은 주지 않는다."""

    name: str
    # 그 옷이 나온 사진의 비중(%). 작년과 올해의 같은 기간을 견준다
    share_before: float
    share_now: float
    posts: int  # 올해 이 옷이 나온 게시물 수
    sure: bool  # 검색량도 다른 옷보다 강하다
    judged_at: datetime
    products: list[ProductOut]  # 이름과 부위로 찾은 관련 상품. 인기순


class TrendList(BaseModel):
    items: list[TrendItem]  # 점수가 높은 것부터. 유행이 아닌 키워드는 없다
    # 사진에서 찾은 유행. 검색도 강한 것부터, 그 안에서는 비중이 많이 늘어난 것부터
    photos: list[PhotoTrendItem]
    # 검색량을 가장 최근에 판정한 때. 한 번도 없으면 null
    judged_at: datetime | None


class GraphPoint(BaseModel):
    week: date
    value: float  # 계절을 뺀 값. 1년 전 한 해의 평균이 100이다


class TrendGraph(BaseModel):
    keyword: str
    points: list[GraphPoint]


@router.get("")
def list_trends(session: SessionDep) -> TrendList:
    trends = session.scalars(
        select(Trend)
        .where(Trend.type != TrendType.NONE)
        .order_by(Trend.score.desc(), Trend.keyword.collate("C"))
    ).all()
    photos = session.scalars(
        select(PhotoTrend).order_by(
            PhotoTrend.sure.desc(),
            (PhotoTrend.share_now - PhotoTrend.share_before).desc(),
            PhotoTrend.name.collate("C"),
        )
    ).all()
    listed = load() + found(session)
    return TrendList(
        items=[
            TrendItem(
                **TrendOut.model_validate(trend).model_dump(),
                products=by_rank(
                    session, RELATED, named(words_of(trend.keyword, listed))
                ),
            )
            for trend in trends
        ],
        photos=[
            PhotoTrendItem(
                name=photo.name,
                share_before=round(photo.share_before * 100, 1),
                share_now=round(photo.share_now * 100, 1),
                posts=photo.posts,
                sure=photo.sure,
                judged_at=photo.judged_at,
                products=by_rank(session, RELATED, worn(photo.name)),
            )
            for photo in photos
        ],
        judged_at=session.scalar(select(func.max(Trend.judged_at))),
    )


@router.get("/{keyword}/graph", responses=errors(404, 503))
def get_graph(keyword: str, session: SessionDep) -> TrendGraph:
    """검색량을 저장하지 않아서 볼 때마다 다시 받아 계산하고 버린다."""
    listed = load() + found(session)
    asked = next((k for k in listed if k.name == keyword), None)
    if asked is None:
        raise HTTPException(404, "없는 키워드예요")
    try:
        series = datalab.weekly(
            asked.words,
            datalab.today() - datalab.DAY,
            count=lambda: count_call(session, GRAPH_LIMIT),
        )
    except datalab.OverLimit:
        raise HTTPException(503, "오늘은 그래프를 더 보여 드릴 수 없어요") from None
    except datalab.Unavailable:
        raise HTTPException(503, "지금은 그래프를 불러오지 못했어요") from None
    values = without_season(series.weeks, series.values)
    points = list(zip(series.weeks, values, strict=True))[-GRAPH_WEEKS:]
    before = [value for _, value in points[: GRAPH_WEEKS - YEAR]]
    base = sum(before) / len(before) if before else 0
    if not base:  # 작년에 거의 없던 말은 견줄 평균이 없다. 가장 큰 값을 100으로 둔다
        base = max(value for _, value in points) or 1
    return TrendGraph(
        keyword=keyword,
        points=[
            GraphPoint(week=week, value=round(value / base * 100, 1))
            for week, value in points
        ],
    )
