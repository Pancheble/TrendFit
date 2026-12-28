"""하루 한 번 글을 모아 새 키워드를 찾고 유형을 판정한다(ADR-0003): `python -m app.trend.batch`

글은 `TREND_COLLECT`를 켠 곳에서만 모은다(시험과 CI가 매체를 부르지 않게).

compose.yaml이 하루에 한 번 부른다. 배포(#43)에서는 EventBridge 스케줄이 같은 명령을 부른다.
검색량은 판정하는 동안만 들고 있고 저장하지 않는다. 받지 못한 키워드는 건드리지 않아서
마지막 판정과 그 날짜가 남는다.
"""

import logging
import os
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import get_engine
from app.trend import collect, datalab
from app.trend.extract import candidates
from app.trend.found import as_keyword, found
from app.trend.judge import Judgement, judge
from app.trend.keywords import Keyword, load
from app.trend.models import (
    CollectedPost,
    DatalabCalls,
    FoundKeyword,
    Trend,
    TrendType,
)

logger = logging.getLogger(__name__)

RECENT = timedelta(days=14)  # 후보를 뽑는 글
RISING = (TrendType.STEADY, TrendType.FLASH)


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


def check(session: Session, keyword: Keyword) -> tuple[Judgement, date] | None:
    """검색량으로 판정한다. 받지 못했거나 자료가 모자라면 None이고, 키가 없으면 NoKey다."""
    try:
        series = datalab.weekly(
            keyword.words,
            datalab.today() - datalab.DAY,
            count=lambda: count_call(session),  # 배치는 한도로 막지 않는다
        )
    except datalab.NoKey:
        raise
    except datalab.Unavailable as error:
        logger.warning("%s의 마지막 판정을 그대로 둠: %s", keyword.name, error)
        return None
    result = judge(series.weeks, series.values)
    if result is None:
        logger.info("%s: 아직 판정할 만큼 자료가 없다", keyword.name)
        return None
    return result, series.weeks[-1]


def save(session: Session, name: str, result: Judgement, week: date) -> None:
    values = {
        "type": result.type,
        "score": result.score,
        "reason": result.reason,
        "year_on_year": result.year_on_year,
        "week": week,
        "judged_at": datetime.now(UTC),
    }
    session.execute(
        insert(Trend)
        .values(keyword=name, **values)
        .on_conflict_do_update(index_elements=[Trend.keyword], set_=values)
    )
    session.commit()


def run(session: Session, keywords: Sequence[Keyword]) -> int:
    """새로 판정한 키워드 수를 돌려준다."""
    # 목록에서 뺀 키워드는 화면에서도 빠진다
    names = [keyword.name for keyword in keywords]
    session.execute(delete(Trend).where(Trend.keyword.not_in(names)))
    session.commit()
    judged = 0
    for keyword in keywords:
        try:
            checked = check(session, keyword)
        except datalab.NoKey as error:
            logger.warning("판정을 그만둠: %s", error)
            break
        if checked:
            save(session, keyword.name, *checked)
            judged += 1
    return judged


def discover(session: Session, listed: Sequence[Keyword]) -> tuple[list[str], int]:
    """(후보, 검색량으로 확인돼 새로 올린 수). 확인되지 않은 후보는 남기지 않는다."""
    # 유행이 끝난 말은 다시 후보가 될 때까지 묻지 않는다
    faded = select(Trend.keyword).where(Trend.type.not_in(RISING))
    session.execute(delete(FoundKeyword).where(FoundKeyword.name.in_(faded)))
    session.commit()
    posts = session.execute(
        select(CollectedPost.body, CollectedPost.hashtags).where(
            CollectedPost.posted_at >= datetime.now(UTC) - RECENT
        )
    ).tuples()
    known = [word for k in listed for word in (k.name, *k.words)]
    new = candidates(posts, known)
    confirmed = 0
    for name in new:
        try:
            checked = check(session, as_keyword(name))
        except datalab.NoKey as error:
            logger.warning("후보를 확인하지 못함: %s", error)
            break
        if checked and checked[0].type in RISING:
            session.add(FoundKeyword(name=name, found_at=datetime.now(UTC)))
            save(session, name, *checked)
            confirmed += 1
    return new, confirmed


def summary(session: Session, candidates: int, judged: int) -> str:
    """후보가 몇 개까지 걸러졌는지. 올라간 수에는 지난 판정이 남은 것도 든다."""
    shown = session.scalar(
        select(func.count()).select_from(Trend).where(Trend.type != TrendType.NONE)
    )
    return (
        f"트렌드 판정: 후보 {candidates}개 → 이번에 검색량으로 판정 {judged}개"
        f" → 트렌드에 올라간 키워드 {shown}개"
    )


def main(session: Session) -> None:
    collecting = bool(os.environ.get("TREND_COLLECT"))
    if collecting:
        read, stored = collect.run(session, collect.load(), datetime.now(UTC))
    listed = load() + found(session)
    judged = run(session, listed)
    if collecting:
        new, confirmed = discover(session, listed)
        print(
            f"수집: 모은 글 {read}개 → 거른 뒤 새 글 {stored}개 → 후보 {len(new)}개"
            f" → 검색량으로 확인 {confirmed}개"
        )
        print(f"후보: {', '.join(new) or '없음'}")
    print(summary(session, len(listed), judged))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with Session(get_engine()) as session:
        main(session)
