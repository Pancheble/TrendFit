"""트렌드 API. 모두에게 같은 값이라 로그인이 필요 없다."""

from datetime import date, datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import and_, func, or_, select

from app.catalog.models import Product
from app.catalog.router import ProductOut
from app.db import SessionDep
from app.reco.router import by_rank
from app.shop.router import errors
from app.trend import datalab
from app.trend.batch import count_call
from app.trend.judge import YEAR, without_season
from app.trend.keywords import load
from app.trend.models import Trend, TrendType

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


class TrendList(BaseModel):
    items: list[TrendItem]  # 점수가 높은 것부터. 유행이 아닌 키워드는 없다
    judged_at: datetime | None  # 가장 최근에 판정한 때. 한 번도 없으면 null


class GraphPoint(BaseModel):
    week: date
    value: float  # 계절을 뺀 값. 1년 전 한 해의 평균이 100이다


class TrendGraph(BaseModel):
    keyword: str
    points: list[GraphPoint]


def related(session: SessionDep, words: tuple[str, ...]) -> list[ProductOut]:
    # ponytail: 상품명만 본다. 검색어를 띄어 쓴 조각이 모두 이름에 있으면 맞다고 본다
    # ("가죽 재킷" → "가죽 블랙 재킷"). 설명, 속성, 영어 이름은 못 찾는다.
    # 검색(#47)이 생기면 그쪽에 맡긴다
    name = func.replace(Product.name, " ", "")
    matches = (
        and_(*(name.icontains(part, autoescape=True) for part in word.split()))
        for word in words
        if word.split()
    )
    return by_rank(session, RELATED, or_(*matches))


@router.get("")
def list_trends(session: SessionDep) -> TrendList:
    trends = session.scalars(
        select(Trend)
        .where(Trend.type != TrendType.NONE)
        .order_by(Trend.score.desc(), Trend.keyword.collate("C"))
    ).all()
    words = {k.name: (*k.words, *k.products) for k in load()}
    return TrendList(
        items=[
            TrendItem(
                **TrendOut.model_validate(trend).model_dump(),
                products=related(
                    session, (trend.keyword, *words.get(trend.keyword, ()))
                ),
            )
            for trend in trends
        ],
        judged_at=session.scalar(select(func.max(Trend.judged_at))),
    )


@router.get("/{keyword}/graph", responses=errors(404, 503))
def get_graph(keyword: str, session: SessionDep) -> TrendGraph:
    """검색량을 저장하지 않아서 볼 때마다 다시 받아 계산하고 버린다."""
    found = next((k for k in load() if k.name == keyword), None)
    if found is None:
        raise HTTPException(404, "없는 키워드예요")
    try:
        series = datalab.weekly(
            found.words,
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
