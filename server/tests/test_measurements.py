"""내 치수는 본인만 읽고 쓴다."""

import logging
import secrets

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app

URL = "/api/me/measurements"
EMPTY = {"shoulder": None, "chest": None, "waist": None, "hip": None, "thigh": None}


def member(email: str) -> TestClient:
    browser = TestClient(app, base_url="https://testserver")
    body = {"email": email, "password": secrets.token_urlsafe(12)}
    assert browser.post("/api/signup", json=body).status_code == 201
    return browser


def test_저장한_치수는_본인에게만_보인다(session: Session) -> None:
    a, b = member("a@example.com"), member("b@example.com")

    assert a.put(URL, json={"chest": 96, "waist": 78.5}).status_code == 200

    assert a.get(URL).json() == EMPTY | {"chest": 96, "waist": 78.5}
    assert b.get(URL).json() == EMPTY
    assert b.delete(URL).status_code == 204
    assert a.get(URL).json()["chest"] == 96

    assert a.put(URL, json={"hip": 95}).json() == EMPTY | {"hip": 95}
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

    with caplog.at_level(logging.DEBUG, logger="app"):
        response = a.put(URL, json={"chest": 98765})

    assert response.status_code == 422
    assert "98765" not in response.text + caplog.text
    assert a.get(URL).json() == EMPTY
