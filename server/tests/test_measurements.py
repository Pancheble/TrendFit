"""내 치수는 본인만 읽고 쓴다."""

import logging
import secrets

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.main import app
from app.shop.models import BodyMeasurements, Consent, ConsentKind, User

URL = "/api/me/measurements"
EMPTY = {"shoulder": None, "chest": None, "waist": None, "hip": None, "thigh": None}


def member(email: str) -> TestClient:
    browser = TestClient(app, base_url="https://testserver")
    body = {"email": email, "password": secrets.token_urlsafe(12)}
    assert browser.post("/api/signup", json=body).status_code == 201
    return browser


def agree(browser: TestClient) -> None:
    consents = browser.get("/api/me/tryon-setup").json()["consents"]
    version = next(c["version"] for c in consents if c["kind"] == "body")
    body = {"kind": "body", "version": version}
    assert browser.post("/api/me/consents", json=body).status_code == 204


def test_저장한_치수는_본인에게만_보인다(session: Session) -> None:
    a, b = member("a@example.com"), member("b@example.com")
    agree(a)

    assert a.put(URL, json={"chest": 96, "waist": 78.5}).status_code == 200

    assert a.get(URL).json() == EMPTY | {"chest": 96, "waist": 78.5}
    assert b.get(URL).json() == EMPTY
    assert b.delete(URL).status_code == 204
    assert a.get(URL).json()["chest"] == 96

    assert a.put(URL, json={"hip": 95}).json() == EMPTY | {"hip": 95}
    assert a.delete(URL).status_code == 204
    assert a.get(URL).json() == EMPTY


def test_동의하지_않으면_저장은_거절하고_읽기와_지우기는_된다(
    session: Session,
) -> None:
    a = member("a@example.com")
    assert a.put(URL, json={"chest": 96}).status_code == 403

    # 신체 치수를 말하지 않던 예전 문구에 한 동의는 치지 않는다
    user_id = session.scalars(select(User.id)).one()
    old = Consent(user_id=user_id, kind=ConsentKind.BODY, version="2026-12-24", text="")
    session.add(old)
    session.commit()
    assert a.put(URL, json={"chest": 96}).status_code == 403

    # 동의를 받기 전에 저장된 치수
    session.add(BodyMeasurements(user_id=user_id, chest=96))
    session.commit()
    assert a.get(URL).json()["chest"] == 96
    assert a.delete(URL).status_code == 204
    assert a.get(URL).json() == EMPTY


def test_로그인하지_않으면_치수를_읽지도_쓰지도_못한다(session: Session) -> None:
    stranger = TestClient(app, base_url="https://testserver")

    assert stranger.get(URL).status_code == 401
    assert stranger.put(URL, json={"chest": 96}).status_code == 401
    assert stranger.delete(URL).status_code == 401


def test_잘못된_치수는_거절하고_보낸_값을_돌려주거나_남기지_않는다(
    session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    a = member("a@example.com")
    agree(a)

    with caplog.at_level(logging.DEBUG, logger="app"):
        response = a.put(URL, json={"chest": 98765})

    assert response.status_code == 422
    assert "98765" not in response.text + caplog.text
    assert a.get(URL).json() == EMPTY


def test_둘레만_지우면_키와_몸무게와_신발은_남고_지운_값은_DB에_없다(
    session: Session,
) -> None:
    a, b = member("a@example.com"), member("b@example.com")
    body = {"height_cm": 163, "weight_kg": 52, "shoe_mm": 240}
    for browser in (a, b):
        agree(browser)
        assert browser.put(URL, json={"chest": 96, "waist": 78}).status_code == 200
        assert browser.put("/api/me/body-profile", json=body).status_code == 200

    assert a.delete(URL, params={"keep_body": True}).status_code == 204

    assert a.get(URL).json() == EMPTY
    assert a.get("/api/me/tryon-setup").json()["body"] == body
    rows = session.execute(
        select(BodyMeasurements.chest, BodyMeasurements.waist)
        .join(User, User.id == BodyMeasurements.user_id)
        .where(User.email == "a@example.com")
    ).all()
    assert rows == [(None, None)]
    assert b.get(URL).json()["chest"] == 96

    assert a.delete(URL).status_code == 204
    assert a.get("/api/me/tryon-setup").json()["body"] is None


def test_피부_타입은_동의를_받고_저장하고_따로_지운다(session: Session) -> None:
    url = "/api/me/skin-type"
    a, b = member("a@example.com"), member("b@example.com")
    assert a.get(url).json() == {"skin_type": None}
    assert a.put(url, json={"skin_type": "dry"}).status_code == 403
    agree(a)

    assert a.put(url, json={"skin_type": "very dry"}).status_code == 422
    assert a.put(url, json={"skin_type": "dry"}).status_code == 200
    assert a.put(URL, json={"chest": 96}).status_code == 200
    assert a.get(url).json() == {"skin_type": "dry"}
    assert b.get(url).json() == {"skin_type": None}

    # 치수와 피부 타입은 서로 지우지 않는다
    assert a.delete(URL).status_code == 204
    assert a.get(url).json() == {"skin_type": "dry"}
    assert a.put(URL, json={"chest": 96}).status_code == 200
    assert a.delete(url).status_code == 204
    assert a.get(url).json() == {"skin_type": None}
    assert a.get(URL).json()["chest"] == 96

    stranger = TestClient(app, base_url="https://testserver")
    assert stranger.get(url).status_code == 401
    assert stranger.put(url, json={"skin_type": "dry"}).status_code == 401
    assert stranger.delete(url).status_code == 401
