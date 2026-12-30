"""한 사람이 하루에 LLM에 말할 수 있는 횟수. 말마다 돈이 들어서 막는다.

- 로그인했으면 회원으로 센다.
- 로그인하지 않았으면 IP로 센다. 쿠키로 세면 지우기만 해도 다시 0이 된다. 같은 공유기를
  쓰는 사람들은 함께 세어져서 한도를 더 넉넉히 둔다. IPv6은 한 사람이 뒤쪽 절반을 마음대로
  바꿀 수 있어 앞 64비트만 본다.
- 예시 해석기는 돈이 들지 않아 세지 않는다. 칩을 고치거나 더 보는 것도 세지 않는다.
- 날은 한국 시간으로 바뀐다. 답을 읽지 못한 말도 부른 것이라 센다.
"""

import hashlib
from datetime import UTC, datetime, timedelta, timezone
from ipaddress import ip_address, ip_network

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.agent.models import ChatCount
from app.shop.models import User

# 재지 않고 정한 시작값이다
MEMBER = 100
VISITOR = 200
KST = timezone(timedelta(hours=9))


def allow(session: Session, user: User | None, ip: str) -> bool:
    """LLM을 부르기 전에 센다. 다 썼으면 False다.

    한 문장으로 세기 때문에 동시에 여러 번 보내도 한도를 넘지 못한다. commit해서 LLM을
    기다리는 동안 DB 연결을 붙잡지 않는다.
    """
    who = hashlib.sha256((str(user.id) if user else _place(ip)).encode()).hexdigest()
    limit = MEMBER if user else VISITOR
    today = datetime.now(UTC).astimezone(KST).date()
    session.execute(delete(ChatCount).where(ChatCount.day < today))
    count = session.scalar(
        insert(ChatCount)
        .values(who=who, day=today, said=1)
        .on_conflict_do_update(
            index_elements=[ChatCount.who, ChatCount.day],
            set_={"said": ChatCount.said + 1},
            where=ChatCount.said < limit,
        )
        .returning(ChatCount.said)
    )
    session.commit()
    return count is not None


def _place(ip: str) -> str:
    try:
        address = ip_address(ip)
    except ValueError:
        return ip
    if address.version == 6:
        return str(ip_network((address, 64), strict=False))
    return ip
