"""시연용 A·B 계정을 만든다. 다시 돌리면 비밀번호를 바꾸고 로그인을 푼다.

비밀번호는 환경 변수 DEMO_A_PASSWORD, DEMO_B_PASSWORD로 받고, 없으면 물어본다.
"""

import os
from getpass import getpass

from pydantic import ValidationError
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import get_engine
from app.shop.auth import hasher
from app.shop.models import LoginAttempt, LoginSession, User
from app.shop.router import Signup

EMAILS = {"A": "demo-a@trendfit.example", "B": "demo-b@trendfit.example"}


def create(session: Session, passwords: dict[str, str]) -> None:
    for name, email in EMAILS.items():
        try:
            Signup(email=email, password=passwords[name])
        except ValidationError:
            raise SystemExit(f"{name} 계정의 비밀번호는 8~128자여야 해요") from None
        password_hash = hasher.hash(passwords[name])
        user_id = session.scalar(
            insert(User)
            .values(email=email, password_hash=password_hash)
            .on_conflict_do_update(
                index_elements=[User.email], set_={"password_hash": password_hash}
            )
            .returning(User.id)
        )
        session.execute(delete(LoginSession).where(LoginSession.user_id == user_id))
        session.execute(delete(LoginAttempt).where(LoginAttempt.email == email))
    session.commit()


if __name__ == "__main__":
    passwords = {
        name: os.environ.get(f"DEMO_{name}_PASSWORD")
        or getpass(f"{name} 계정({email}) 비밀번호: ")
        for name, email in EMAILS.items()
    }
    with Session(get_engine()) as session:
        create(session, passwords)
    print("만들었어요: " + ", ".join(EMAILS.values()))
