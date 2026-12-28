"""후보 순서를 섞었을 때 LLM의 답이 얼마나 흔들리는지 잰다(#62).

    uv run python -m experiments.llm_order

가상 사용자마다 같은 후보를 REPEATS번 묻는다. 한 번은 늘 같은 순서로, 한 번은 매번 섞어서
넣는다. 같은 순서로 넣어도 달라지는 몫을 빼야 섞어서 달라진 몫을 알 수 있다.

앱과 같은 함수(app.reco.home.arrange)를 부른다. 진짜 모델을 끼우면 돈이 드니 먼저
PEOPLE과 REPEATS를 본다. 탭 둘 x 두 방법 x PEOPLE x REPEATS번 부른다. Docker로 시험용
PostgreSQL을 새로 띄우고 끝나면 지운다. 이미 있는 DB는 건드리지 않는다.
"""

import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from itertools import combinations
from pathlib import Path
from random import Random
from statistics import fmean, median
from uuid import UUID

from alembic import command
from alembic.config import Config
from sqlalchemy import insert
from sqlalchemy.orm import Session
from testcontainers.community.postgres import PostgresContainer

from app.db import get_engine
from app.reco import home, llm, ranking
from app.reco.models import Action
from app.reco.router import SHOWN
from experiments.virtual_users import (
    DAYS_PER_ACTION,
    START,
    join,
    make_person,
    prepare,
    random_taste,
)

PEOPLE, REPEATS, ACTIONS = 10, 5, 20
WAYS = {"같은 순서로 넣음": False, "섞어서 넣음": True}


@dataclass
class Result:
    asked: int = 0
    failed: int = 0
    sample: bool = False
    durations: list[int] = field(default_factory=list)
    tokens: int = 0
    cost_usd: Decimal = Decimal(0)
    top: list[float] = field(default_factory=list)  # 화면에 나오는 상품이 겹치는 비율
    pairs: list[float] = field(default_factory=list)  # 두 상품의 앞뒤가 같은 비율


def same_top(one: Sequence[UUID], other: Sequence[UUID]) -> float:
    size = min(SHOWN, len(one))
    return len(set(one[:size]) & set(other[:size])) / size


def same_pairs(one: Sequence[UUID], other: Sequence[UUID]) -> float:
    place = {product_id: n for n, product_id in enumerate(other)}
    return fmean(place[a] < place[b] for a, b in combinations(one, 2))


def shortlists(session: Session, people: int) -> list[home.Shortlist]:
    """빈 DB에 상품과 가상 사용자의 행동을 넣고 앱처럼 후보를 줄인다."""
    products = prepare(session)
    crowd = random_taste(Random("crowd:llm"), products)
    persons = [make_person(62, "slot", n, products, crowd) for n in range(people)]
    join(session, [person.id for person in persons])
    session.execute(
        insert(Action),
        [p.act(step) for p in persons for step in range(1, ACTIONS + 1)],
    )
    ranking.rebuild(session)
    items = home.catalog(session)
    users = {person.id for person in persons}
    today = (START + timedelta(days=DAYS_PER_ACTION * ACTIONS)).date()
    memories = home.remember(session, users, today)
    skip = home.excluded(session, users)
    # ponytail: 산 옷과 비슷해서 깎는 것은 뺐다. 흔들리는 정도에는 상관없다
    return [
        home.Shortlist(p.id, tab, chosen, memories[p.id], {})
        for p in persons
        for tab in home.Tab
        if len(chosen := home.choose(items, tab, memories[p.id], skip[p.id], {})) > 1
        and home.clues_of(tab, memories[p.id])
    ]


def measure(
    given: Sequence[home.Shortlist], shuffle: bool, repeats: int = REPEATS
) -> Result:
    """후보마다 repeats번 묻고 답끼리 둘씩 견준다. 실패한 답은 세기만 한다."""
    result = Result()
    for shortlist in given:
        orders = []
        for turn in range(repeats):
            order, answer = home.arrange(shortlist, Random(turn if shuffle else 0))
            result.asked += 1
            result.sample |= answer.sample
            result.durations.append(answer.duration_ms)
            result.tokens += answer.meter.input_tokens + answer.meter.output_tokens
            result.cost_usd += answer.meter.cost_usd
            if answer.error:
                result.failed += 1
            else:
                orders.append([item.id for item, _ in order])
        for one, other in combinations(orders, 2):
            result.top.append(same_top(one, other))
            result.pairs.append(same_pairs(one, other))
    return result


def main() -> None:
    with PostgresContainer("postgres:18", driver="psycopg") as postgres:
        os.environ["DATABASE_URL"] = postgres.get_connection_url()
        command.upgrade(Config(Path(__file__).parents[1] / "alembic.ini"), "head")
        with Session(get_engine()) as session:
            given = shortlists(session, PEOPLE)
        get_engine().dispose()
    print(f"모델 {llm.NAME}, 후보 {len(given)}묶음, 묶음마다 {REPEATS}번")
    for name, shuffle in WAYS.items():
        found = measure(given, shuffle)
        if found.sample:
            print("※ 예시가 답했다. LLM의 성능이 아니다")
        print(f"[{name}] {found.asked}번 물어 {found.failed}번 실패")
        if found.top:
            print(f"  앞 {SHOWN}개가 겹치는 비율 {fmean(found.top):.1%}")
            print(f"  두 상품의 앞뒤가 같은 비율 {fmean(found.pairs):.1%}")
        print(
            f"  한 번에 중앙값 {median(found.durations)}ms, 토큰 {found.tokens}개, "
            f"${found.cost_usd}"
        )


if __name__ == "__main__":
    main()
