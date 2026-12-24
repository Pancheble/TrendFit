"""비밀번호와 로그인 세션. 다른 모듈은 로그인한 회원을 `CurrentUser`로만 받는다.

회원의 기록을 다루는 API는 회원 ID를 요청에서 받지 않고 `CurrentUser.id`를 쓴다.
"""

import hashlib
import os
import secrets
from datetime import timedelta
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Cookie, Depends, HTTPException, Response
from sqlalchemy import case, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import SessionDep
from app.shop.models import LoginAttempt, LoginSession, User

COOKIE = "session"
LIFETIME = timedelta(days=14)
MAX_ATTEMPTS = 5
LOCK_TIME = timedelta(minutes=10)

hasher = PasswordHasher()  # Argon2id, 라이브러리 기본값
# 없는 계정도 같은 시간이 걸리도록 대신 검사하는 해시
_dummy_hash = hasher.hash(secrets.token_urlsafe(32))

SessionCookie = Annotated[str | None, Cookie(alias=COOKIE)]


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def count_attempt(session: Session, email: str) -> bool:
    """비밀번호를 검사하기 전에 시도를 센다. 막힌 상태면 False.

    한 문장으로 세기 때문에 동시에 여러 번 보내도 제한을 넘지 못한다.
    """
    # ponytail: 이메일로만 센다. 남의 계정을 일부러 잠그거나 여러 이메일에
    # 같은 비밀번호를 넣어 보는 것까지 막으려면 배포 때 IP 제한을 더한다
    expired = LoginAttempt.since <= func.now() - LOCK_TIME
    statement = insert(LoginAttempt).values(email=email, attempts=1, since=func.now())
    attempts = session.scalar(
        statement.on_conflict_do_update(
            index_elements=[LoginAttempt.email],
            set_={
                "attempts": case((expired, 1), else_=LoginAttempt.attempts + 1),
                # 마지막으로 허용한 시도부터 LOCK_TIME 동안 막는다
                "since": case(
                    (expired, func.now()),
                    (LoginAttempt.attempts == MAX_ATTEMPTS - 1, func.now()),
                    else_=LoginAttempt.since,
                ),
            },
        ).returning(LoginAttempt.attempts)
    )
    session.commit()
    assert attempts is not None
    return bool(attempts <= MAX_ATTEMPTS)


def verify_password(user: User | None, password: str) -> bool:
    try:
        hasher.verify(user.password_hash if user else _dummy_hash, password)
    except VerifyMismatchError:
        return False
    return user is not None


def start_session(
    session: Session, response: Response, user: User, old_token: str | None
) -> None:
    """새 토큰을 만들어 쿠키에 담는다. 브라우저에 있던 세션은 버린다."""
    session.execute(
        delete(LoginSession).where(
            (LoginSession.token_hash == _digest(old_token or ""))
            | (
                (LoginSession.user_id == user.id)
                & (LoginSession.expires_at <= func.now())
            )
        )
    )
    token = secrets.token_urlsafe(32)
    session.add(
        LoginSession(
            token_hash=_digest(token),
            user_id=user.id,
            expires_at=func.now() + LIFETIME,
        )
    )
    session.commit()
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(LIFETIME.total_seconds()),
        httponly=True,
        samesite="lax",
        # http로 띄우는 로컬에서만 끈다(compose.yaml)
        secure=os.environ.get("COOKIE_SECURE") != "false",
    )


def end_session(session: Session, response: Response, token: str | None) -> None:
    if token:
        session.execute(
            delete(LoginSession).where(LoginSession.token_hash == _digest(token))
        )
        session.commit()
    response.delete_cookie(COOKIE)


def optional_user(session: SessionDep, token: SessionCookie = None) -> User | None:
    """로그인하지 않아도 되는 API에서 쓴다."""
    return (
        token
        and session.scalar(
            select(User)
            .join(LoginSession, LoginSession.user_id == User.id)
            .where(
                LoginSession.token_hash == _digest(token),
                LoginSession.expires_at > func.now(),
            )
        )
        or None
    )


OptionalUser = Annotated[User | None, Depends(optional_user)]


def current_user(user: OptionalUser) -> User:
    if not user:
        raise HTTPException(401, "로그인이 필요해요")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
