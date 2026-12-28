"""검색량으로 확인된 새 키워드를 후보 목록과 같은 모양으로 읽는다."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.trend.keywords import Keyword
from app.trend.models import FoundKeyword


def as_keyword(name: str) -> Keyword:
    return Keyword(name=name, words=tuple(dict.fromkeys((name, name.replace(" ", "")))))


def found(session: Session) -> list[Keyword]:
    names = session.scalars(select(FoundKeyword.name).order_by(FoundKeyword.name))
    return [as_keyword(name) for name in names]
