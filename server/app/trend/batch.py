"""하루 한 번 키워드의 유형을 판정한다(ADR-0003): `python -m app.trend.batch`

compose.yaml이 하루에 한 번 부른다. 배포(#43)에서는 EventBridge 스케줄이 같은 명령을 부른다.
검색량은 판정하는 동안만 들고 있고 저장하지 않는다. 받지 못한 키워드는 건드리지 않아서
마지막 판정과 그 날짜가 남는다.
"""

import logging
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import get_engine
from app.trend import datalab
from app.trend.judge import judge
from app.trend.keywords import Keyword, load
from app.trend.models import DatalabCalls, Trend

logger = logging.getLogger(__name__)


def count_call(session: Session) -> int:
    """오늘 부른 수를 하나 늘리고 돌려준다. 한 문장이라 동시에 불러도 빠지지 않는다."""
    statement = insert(DatalabCalls).values(day=datalab.today(), count=1)
    count: int | None = session.scalar(
        statement.on_conflict_do_update(
            index_elements=[DatalabCalls.day], set_={"count": DatalabCalls.count + 1}
        ).returning(DatalabCalls.count)
    )
    session.commit()
    assert count is not None
    return count


def run(session: Session, keywords: Sequence[Keyword]) -> int:
    """새로 판정한 키워드 수를 돌려준다."""
    # 목록에서 뺀 키워드는 화면에서도 빠진다
    names = [keyword.name for keyword in keywords]
    session.execute(delete(Trend).where(Trend.keyword.not_in(names)))
    session.commit()
    judged = 0
    for keyword in keywords:
        count_call(session)
        try:
            series = datalab.weekly(keyword.words, datalab.today() - datalab.DAY)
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


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with Session(get_engine()) as session:
        listed = load()
        print(f"트렌드 판정: 키워드 {len(listed)}개 중 {run(session, listed)}개")
