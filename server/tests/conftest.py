"""서버 API를 진짜 PostgreSQL에 붙여 시험하는 준비. Docker만 켜져 있으면 된다."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from testcontainers.community.postgres import PostgresContainer

from app.db import Base, get_engine
from app.main import app


@pytest.fixture(scope="session")
def alembic_config() -> Iterator[Config]:
    """새 PostgreSQL을 띄우고 배포할 때와 같은 마이그레이션으로 표를 만든다."""
    with PostgresContainer("postgres:18", driver="psycopg") as postgres:
        os.environ["DATABASE_URL"] = postgres.get_connection_url()
        config = Config(Path(__file__).parent.parent / "alembic.ini")
        command.upgrade(config, "head")
        yield config
        get_engine().dispose()


@pytest.fixture
def session(alembic_config: Config) -> Iterator[Session]:
    """상품을 준비하는 연결. API가 볼 수 있게 commit한다.

    되돌리기(rollback) 대신 시험이 끝나면 표를 비운다. 그래야 동시 주문처럼
    연결이 여러 개인 시험도 같은 방식으로 쓸 수 있다.
    """
    with Session(get_engine()) as session:
        yield session
        session.rollback()
        for table in reversed(Base.metadata.sorted_tables):
            session.execute(table.delete())
        session.commit()


@pytest.fixture
def client(alembic_config: Config) -> TestClient:
    return TestClient(app)
