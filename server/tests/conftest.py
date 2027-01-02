"""서버 API를 진짜 PostgreSQL(검색은 OpenSearch도)에 붙여 시험하는 준비. Docker만 켜져 있으면 된다."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from testcontainers.community.postgres import PostgresContainer
from testcontainers.core.container import DockerContainer
from testcontainers.core.image import DockerImage
from testcontainers.core.wait_strategies import HttpWaitStrategy

from app.db import Base, get_engine
from app.main import app

# 셸에 켜 두었어도 시험은 진짜 LLM을 부르지 않는다
os.environ.pop("AGENT_MODEL", None)
os.environ.pop("AGENT_TALK", None)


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


@pytest.fixture(scope="session")
def search_url() -> Iterator[str]:
    """로컬과 같은 이미지로 검색 엔진을 띄운다. 검색 시험만 쓴다."""
    folder = Path(__file__).parents[2] / "search"
    ready = HttpWaitStrategy(9200, "/_cluster/health").with_startup_timeout(120)
    with (
        DockerImage(folder, tag="trendfit-search-test", clean_up=False) as image,
        DockerContainer(str(image))
        .with_exposed_ports(9200)
        .waiting_for(ready) as engine,
    ):
        yield f"http://{engine.get_container_host_ip()}:{engine.get_exposed_port(9200)}"


@pytest.fixture
def search(search_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SEARCH_URL", search_url)
