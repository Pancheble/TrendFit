import logging
import secrets
from datetime import timedelta

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.demo_accounts import EMAILS, create
from app.main import app
from app.shop.models import LoginAttempt, LoginSession, User

# 시험에서만 쓰는 값. 실행할 때마다 새로 만든다
PASSWORD = secrets.token_urlsafe(12)
WRONG = secrets.token_urlsafe(12)


@pytest.fixture
def browser(session: Session) -> TestClient:
    """쿠키를 따로 가지는 브라우저 하나. 세션 쿠키가 Secure라서 https로 부른다."""
    return TestClient(app, base_url="https://testserver")


def another() -> TestClient:
    return TestClient(app, base_url="https://testserver")


def body(email: str = "a@example.com", password: str = PASSWORD) -> dict[str, str]:
    return {"email": email, "password": password}


def test_가입하고_로그아웃하고_다시_로그인한다(browser: TestClient) -> None:
    joined = browser.post("/api/signup", json=body(" A@Example.com "))
    assert joined.status_code == 201
    assert joined.json()["email"] == "a@example.com"
    cookie = joined.headers["set-cookie"].lower()
    assert all(flag in cookie for flag in ("httponly", "secure", "samesite=lax"))
    assert browser.get("/api/me").json() == joined.json()

    token = browser.cookies["session"]
    assert browser.post("/api/logout").status_code == 204
    assert browser.get("/api/me").status_code == 401
    # 로그아웃한 토큰은 다시 넣어도 못 쓴다
    stolen = another()
    stolen.cookies.set("session", token)
    assert stolen.get("/api/me").status_code == 401

    assert browser.post("/api/login", json=body()).status_code == 200
    assert browser.get("/api/me").json() == joined.json()


def test_비밀번호와_토큰은_해시로만_저장한다(
    browser: TestClient, session: Session
) -> None:
    browser.post("/api/signup", json=body())

    assert session.scalars(select(User.password_hash)).one().startswith("$argon2id$")
    stored = session.scalars(select(LoginSession.token_hash)).one()
    assert stored != browser.cookies["session"]


def test_틀린_비밀번호와_없는_계정은_같은_응답이다(browser: TestClient) -> None:
    browser.post("/api/signup", json=body())

    wrong = another().post("/api/login", json=body(password=WRONG))
    missing = another().post("/api/login", json=body("no@example.com"))

    assert wrong.status_code == missing.status_code == 401
    assert wrong.json() == missing.json()


def test_이미_있는_이메일은_이유를_알려_주지_않고_거절한다(
    browser: TestClient,
) -> None:
    browser.post("/api/signup", json=body())

    again = another().post("/api/signup", json=body("A@example.com", WRONG))

    assert again.status_code == 400
    assert "set-cookie" not in again.headers
    assert not any(word in again.json()["detail"] for word in ("이미", "있는", "중복"))


@pytest.mark.parametrize("email", ["a@example.com", "no@example.com"])
def test_여러_번_틀리면_잠시_막혔다가_풀린다(
    browser: TestClient, session: Session, email: str
) -> None:
    browser.post("/api/signup", json=body())
    for _ in range(5):
        response = browser.post("/api/login", json=body(email, WRONG))
        assert response.status_code == 401

    # 맞는 비밀번호도 막힌다. 다른 이메일은 막히지 않는다
    assert browser.post("/api/login", json=body(email)).status_code == 429
    other = browser.post("/api/login", json=body("other@example.com"))
    assert other.status_code == 401

    session.execute(
        update(LoginAttempt).values(since=LoginAttempt.since - timedelta(minutes=10))
    )
    session.commit()

    after = browser.post("/api/login", json=body(email))
    assert after.status_code == (200 if email == "a@example.com" else 401)


def test_로그인에_성공하면_틀린_횟수를_지운다(browser: TestClient) -> None:
    browser.post("/api/signup", json=body())
    for _ in range(2):
        for _ in range(4):
            browser.post("/api/login", json=body(password=WRONG))
        assert browser.post("/api/login", json=body()).status_code == 200


def test_만료된_세션은_쓸_수_없다(browser: TestClient, session: Session) -> None:
    browser.post("/api/signup", json=body())
    session.execute(
        update(LoginSession).values(
            expires_at=LoginSession.expires_at - timedelta(days=15)
        )
    )
    session.commit()

    assert browser.get("/api/me").status_code == 401


def test_다른_사람의_정보는_볼_수_없다(browser: TestClient) -> None:
    a = browser.post("/api/signup", json=body()).json()
    other = another()
    b = other.post("/api/signup", json=body("b@example.com")).json()

    # 내 정보는 쿠키로만 정해진다. 남의 ID를 보내도 내 것만 나온다
    assert browser.get("/api/me", params={"user_id": b["id"]}).json() == a
    assert other.get("/api/me").json() == b
    assert browser.get(f"/api/users/{b['id']}").status_code == 404
    assert another().get("/api/me").status_code == 401
    forged = another()
    forged.cookies.set("session", b["id"])
    assert forged.get("/api/me").status_code == 401


def test_회원_ID를_경로로_받는_API가_없다(alembic_config: Config) -> None:
    """남의 기록을 고를 방법이 생기면 실패한다. 회원은 `CurrentUser`로 받는다."""
    assert not [path for path in app.openapi()["paths"] if "user" in path]


@pytest.mark.parametrize(
    "wrong",
    [{"email": "이메일아님"}, {"password": "짧음"}, {"password": "x" * 129}],
    ids=["이메일", "짧은 비밀번호", "긴 비밀번호"],
)
def test_거절_응답과_로그에_비밀번호가_실리지_않는다(
    browser: TestClient,
    caplog: pytest.LogCaptureFixture,
    wrong: dict[str, str],
) -> None:
    caplog.set_level(logging.DEBUG)
    sent = body() | wrong

    response = browser.post("/api/signup", json=sent)

    assert response.status_code == 422
    assert sent["password"] not in response.text
    assert sent["password"] not in caplog.text


def test_JSON이_아닌_로그인_요청은_받지_않는다(browser: TestClient) -> None:
    """다른 사이트의 폼이 대신 로그인시키지 못한다."""
    browser.post("/api/signup", json=body())
    response = another().post(
        "/api/login",
        content=f'{{"email":"a@example.com","password":"{PASSWORD}"}}',
        headers={"content-type": "text/plain"},
    )
    assert response.status_code == 422
    assert PASSWORD not in response.text


def test_시연_계정을_만들고_다시_만들면_비밀번호가_바뀐다(
    browser: TestClient, session: Session
) -> None:
    create(session, {"A": PASSWORD, "B": PASSWORD})
    create(session, {"A": WRONG, "B": PASSWORD})

    a = browser.post("/api/login", json=body(EMAILS["A"], WRONG))
    b = another().post("/api/login", json=body(EMAILS["B"]))

    assert (a.status_code, b.status_code) == (200, 200)
    assert len(session.scalars(select(User)).all()) == 2


def test_로그인하지_않아도_상품을_볼_수_있다(browser: TestClient) -> None:
    assert browser.get("/api/products").status_code == 200
