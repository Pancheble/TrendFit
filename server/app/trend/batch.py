"""하루 한 번 키워드의 유형을 판정한다(ADR-0003): `python -m app.trend.batch`

compose.yaml이 하루에 한 번 부른다. 배포(#43)에서는 EventBridge 스케줄이 같은 명령을 부른다.
검색량은 판정하는 동안만 들고 있고 저장하지 않는다. 받지 못한 키워드는 건드리지 않아서
마지막 판정과 그 날짜가 남는다.
"""

import logging
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import get_engine
from app.trend import datalab
from app.trend.judge import judge
from app.trend.keywords import Keyword, load
from app.trend.models import DatalabCalls, Trend, TrendType

logger = logging.getLogger(__name__)


def count_call(session: Session, limit: int | None = None) -> None:
    """데이터랩에 보내기 직전에 오늘 보낸 수를 하나 늘린다. 다 썼으면 OverLimit을 낸다.

    확인하고 늘리는 것이 한 문장이라, 남은 한 번을 여럿이 동시에 써도 하나만 보낸다.
    """
    statement = insert(DatalabCalls).values(day=datalab.today(), count=1)
    count = session.scalar(
        statement.on_conflict_do_update(
            index_elements=[DatalabCalls.day],
            set_={"count": DatalabCalls.count + 1},
            where=None if limit is None else DatalabCalls.count < limit,
        ).returning(DatalabCalls.count)
    )
    session.commit()
    if count is None:
        raise datalab.OverLimit(f"오늘 {limit}번을 다 썼다")


def run(session: Session, keywords: Sequence[Keyword]) -> int:
    """새로 판정한 키워드 수를 돌려준다."""
    # 목록에서 뺀 키워드는 화면에서도 빠진다
    names = [keyword.name for keyword in keywords]
    session.execute(delete(Trend).where(Trend.keyword.not_in(names)))
    session.commit()
    judged = 0
    for keyword in keywords:
        try:
            series = datalab.weekly(
                keyword.words,
                datalab.today() - datalab.DAY,
                count=lambda: count_call(session),  # 배치는 한도로 막지 않는다
            )
        except datalab.NoKey as error:
            logger.warning("판정을 그만둠: %s", error)
            break
        except datalab.Unavailable as error:
            logger.warning("%s의 마지막 판정을 그대로 둠: %s", keyword.name, error)
            continue
        result = judge(series.weeks, series.values)
        if result is None:
            logger.info("%s: 아직 판정할 만큼 자료가 없다", keyword.name)
            continue
        values = {
            "type": result.type,
            "score": result.score,
            "reason": result.reason,
            "year_on_year": result.year_on_year,
            "week": series.weeks[-1],
            "judged_at": datetime.now(UTC),
        }
        session.execute(
            insert(Trend)
            .values(keyword=keyword.name, **values)
            .on_conflict_do_update(index_elements=[Trend.keyword], set_=values)
        )
        session.commit()
        judged += 1
    return judged


def summary(session: Session, candidates: int, judged: int) -> str:
    """후보가 몇 개까지 걸러졌는지. 올라간 수에는 지난 판정이 남은 것도 든다."""
    shown = session.scalar(
        select(func.count()).select_from(Trend).where(Trend.type != TrendType.NONE)
    )
    return (
        f"트렌드 판정: 후보 {candidates}개 → 이번에 검색량으로 판정 {judged}개"
        f" → 트렌드에 올라간 키워드 {shown}개"
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with Session(get_engine()) as session:
        listed = load()
        judged = run(session, listed)
        print(summary(session, len(listed), judged))
