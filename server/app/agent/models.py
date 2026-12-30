from datetime import date

from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ChatCount(Base):
    """한 사람이 그날 대화로 말한 횟수. 무슨 말을 했는지는 남기지 않는다.

    지난 날의 줄은 다음에 셀 때 지운다(limit.py).
    """

    __tablename__ = "chat_counts"

    who: Mapped[str] = mapped_column(primary_key=True)  # 회원 ID나 IP의 SHA-256
    day: Mapped[date] = mapped_column(primary_key=True)
    said: Mapped[int]
