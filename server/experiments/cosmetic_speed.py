"""실제 화장품이 들어 있을 때 성분 추천의 응답 시간을 잰다(#113).

    uv run python -m experiments.cosmetic_speed --here   DATABASE_URL의 DB에서. 읽기만 한다
    uv run python -m experiments.cosmetic_speed --real   받아 둔 원본을 시험용 DB에 등록해서
    uv run python -m experiments.cosmetic_speed          흉내 낸 화장품으로

뒤의 둘은 Docker로 시험용 PostgreSQL을 새로 띄웠다가 끝나면 지운다. --real은
data/open_beauty_facts/의 파일을 읽고 사진은 받지 않는다. 흉내 낸 화장품은 수, 성분을
알아본 비율, 상품마다 적힌 성분 수를 실제 자료에 맞춘 것이고 실제 상품이 아니다. 둘 다
신발은 수만 맞춘 가짜다. 결과는 docs/algorithms/COSMETICS.md에 있다.
"""

import argparse
import os
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.catalog import ingest
from app.catalog.models import ItemData, ObfItem, Product
from app.catalog.sources import ABO, OBF
from app.contract import Attributes, Category, ProductKind
from app.cosmetics import count
from app.cosmetics.dictionary import NAMES
from app.cosmetics.models import IngredientList, ProductIngredient
from app.cosmetics.names import INGREDIENTS
from app.db import get_engine
from app.main import app
from app.seed import seed

URL = "/api/cosmetics/recommendations"
REQUESTS = 20
# 등록한 실제 상품의 수(docs/architecture/reference/catalog-import.md)
CARE = {Category.SKINCARE: 4_929, Category.HAIRCARE: 3_597, Category.LIP: 716}
OTHERS = 8_165
# 전성분이 적힌 27,302개에서 센 비율(docs/algorithms/COSMETICS.md)
WHOLE = 7_438 / 27_302  # 이름을 모두 알아본 제품
KNOWN = 0.826  # 알아본 연결
EACH = 19  # 상품마다 적힌 성분 수

CASES: dict[str, dict[str, Any]] = {
    "조건 없음": {},
    "향료 빼기": {"exclude": ["fragrances"]},
    "향료·알코올·파라벤·실리콘 빼기": {
        "exclude": ["fragrances", "alcohols", "parabens", "silicones"]
    },
    "히알루론산 넣기": {"include": ["hyaluronics"]},
    "건성, 히알루론산 넣고 향료 빼기": {
        "skin_type": "dry",
        "include": ["hyaluronics"],
        "exclude": ["fragrances"],
    },
    "민감성": {"skin_type": "sensitive"},
    "스킨케어, 건성": {"category": "skincare", "skin_type": "dry"},
}


def label(rng: Random, names: Sequence[str], weights: Sequence[float]) -> str:
    size = max(3, round(rng.gauss(EACH, 8)))
    picked = dict.fromkeys(rng.choices(names, weights, k=size))
    strange = 0.0 if rng.random() < WHOLE else (1 - KNOWN) / (1 - WHOLE)
    return ", ".join(
        f"Unlisted Extract {rng.randrange(20_000)}" if rng.random() < strange else name
        for name in picked
    )


def pretend(session: Session) -> None:
    rng = Random(113)
    # 자주 쓰는 성분일수록 앞에 온다
    names = list(dict.fromkeys((*(row[0] for row in NAMES), *INGREDIENTS)))
    weights = [1 / (place + 5) for place in range(len(names))]
    kinds = [kind for kind, count in CARE.items() for _ in range(count)]
    session.execute(
        insert(ObfItem),
        [
            {
                "source_id": f"{n:013}",
                "source_url": f"https://example.com/{n}",
                "fetched_on": date(2026, 12, 27),
                "data": ItemData(
                    name=f"Cosmetic {n}",
                    category=kind,
                    ingredients=label(rng, names, weights),
                ),
            }
            for n, kind in enumerate(kinds, 1)
        ],
    )


def fill(session: Session, real: bool = False) -> None:
    """수집만 바꿔 끼우고 등록은 앱의 것을 그대로 돌린다. 사진은 받지 않는다."""
    seed(session)
    if real:
        ingest.collect(session, OBF)
    else:
        pretend(session)
    session.execute(
        insert(Product),
        [
            {
                "kind": ProductKind.REAL,
                "name": f"Shoe {n}",
                "source": ABO,
                "attributes": Attributes(category=Category.SHOES),
            }
            for n in range(OTHERS)
        ],
    )
    for turn in ("처음 등록", "그대로 다시 등록"):
        start = perf_counter()
        ingest.register(session, OBF)
        session.commit()
        print(f"{turn}: {perf_counter() - start:.1f}초")


def measure(client: TestClient, body: dict[str, Any]) -> tuple[list[float], int]:
    times, total = [], 0
    for _ in range(REQUESTS + 1):
        start = perf_counter()
        response = client.post(URL, json=body)
        times.append(1000 * (perf_counter() - start))
        assert response.status_code == 200, response.text
        total = response.json()["total"]
    return sorted(times[1:]), total  # 첫 요청은 준비 시간이 섞여 뺀다


def report(session: Session) -> str:
    lists = session.execute(
        select(IngredientList.source, func.count()).group_by(IngredientList.source)
    )
    links = session.scalar(select(func.count()).select_from(ProductIngredient))
    counted = ", ".join(f"{source} {count:,}개" for source, count in lists)
    client = TestClient(app)
    rows = [
        f"전성분이 든 상품: {counted}. 상품-성분 연결 {links:,}건\n",
        "| 조건 | 나온 상품 | 중앙값 | 95% |",
        "| --- | ---: | ---: | ---: |",
    ]
    for name, conditions in CASES.items():
        body: dict[str, Any] = {"conditions": conditions}
        times, total = measure(client, body)
        found = [(name, times)]
        if not conditions:
            last = max(0, total - 24)
            found.append(
                ("조건 없음, 맨 끝", measure(client, body | {"offset": last})[0])
            )
        rows += [
            f"| {case} | {total:,} | {median(ms):.0f}ms "
            f"| {ms[int(len(ms) * 0.95) - 1]:.0f}ms |"
            for case, ms in found
        ]
    return "\n".join(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="성분 추천의 응답 시간을 잰다")
    parser.add_argument("--here", action="store_true", help="DATABASE_URL의 DB에서")
    parser.add_argument("--real", action="store_true", help="받아 둔 원본으로")
    args = parser.parse_args()
    if args.here:
        with Session(get_engine()) as session:
            print(report(session))
        return

    from alembic import command
    from alembic.config import Config
    from testcontainers.community.postgres import PostgresContainer

    with PostgresContainer("postgres:18", driver="psycopg") as postgres:
        os.environ["DATABASE_URL"] = postgres.get_connection_url()
        command.upgrade(Config(Path(__file__).parents[1] / "alembic.ini"), "head")
        with Session(get_engine()) as session:
            fill(session, args.real)
            if args.real:
                print(count.report(count.from_db(session)[OBF]))
            else:
                print("흉내 낸 화장품이다. 실제 상품이 아니다")
            print(report(session))
        get_engine().dispose()


if __name__ == "__main__":
    main()
