from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import DateTime, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class TrendType(StrEnum):
    STEADY = "steady"  # 꾸준히 유행
    FLASH = "flash"  # 반짝 유행
    SEASON = "season"  # 시즌. 매년 오는 때라 유행으로 보지 않는다
    NONE = "none"  # 유행이 아니다


class Trend(Base):
    """키워드의 마지막 판정. 우리가 계산한 것만 두고 검색량은 두지 않는다.

    자료를 받지 못한 날에는 줄을 고치지 않아서, 마지막 판정과 그 날짜가 남는다.
    """

    __tablename__ = "trends"

    keyword: Mapped[str] = mapped_column(primary_key=True)
    type: Mapped[TrendType] = mapped_column(String)
    score: Mapped[int]  # 0~100
    reason: Mapped[str]  # 화면에 보이는 문장
    # 작년 같은 때보다 몇 % 늘었나. 작년에 거의 없던 말이면 null
    year_on_year: Mapped[int | None]
    week: Mapped[date]  # 판정에 쓴 마지막 주의 첫날
    judged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DatalabCalls(Base):
    """날마다 데이터랩에 보낸 수. 다시 물은 것도 센다.

    한 달 한도(50,000번)를 화면 조회가 다 쓰지 않게 한다.
    """

    __tablename__ = "datalab_calls"

    day: Mapped[date] = mapped_column(primary_key=True)
    count: Mapped[int]


class CollectedPost(Base):
    """매체에서 모은 글. 본문, 해시태그, 게시 시각, 출처만 둔다(쓴 사람은 두지 않는다)."""

    __tablename__ = "collected_posts"

    digest: Mapped[str] = mapped_column(primary_key=True)  # 같은 글을 거르는 값
    source: Mapped[str]
    body: Mapped[str]
    hashtags: Mapped[list[str]] = mapped_column(JSONB)
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class FoundKeyword(Base):
    """모은 글에서 찾았고 검색량으로 유행이 확인된 키워드. keywords.json의 말과 함께 판정한다."""

    __tablename__ = "found_keywords"

    name: Mapped[str] = mapped_column(primary_key=True)
    found_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
