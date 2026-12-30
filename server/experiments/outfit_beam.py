"""코디 조합 실험(#67). 놓치는 코디의 비율과 응답 시간을 잰다.

    uv run python -m experiments.outfit_beam

재는 방법과 결과는 docs/validation/outfit-beam.md에 있다. Docker로 시험용
PostgreSQL을 새로 띄우고 끝나면 지운다. 이미 있는 DB는 건드리지 않는다.

점수, 후보 줄이기, 탐색은 앱의 함수(app.outfit.compose)를 그대로 부른다. 사람은
virtual_users.py의 가상 사용자다.
"""

import json
import os
import platform
import sys
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta
from functools import partial
from math import comb, sqrt
from pathlib import Path
from random import Random
from statistics import fmean, median, stdev
from time import perf_counter
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid5

from alembic import command
from alembic.config import Config
from fastapi import Response
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, insert, make_url, select, text
from sqlalchemy.orm import Session
from testcontainers.community.postgres import PostgresContainer

from app.catalog.models import Product, ProductSize
from app.catalog.virtual import build
from app.contract import Category
from app.db import get_engine
from app.main import app
from app.outfit import compose
from app.outfit.compose import HARMONY_WEIGHT, PARTS, Item, pair_harmony
from app.reco import preference, ranking
from app.reco.models import Action, Ranking, RankingRun
from app.shop.auth import COOKIE, start_session
from app.shop.models import User
from experiments.virtual_users import (
    CROWD,
    CROWD_ACTIONS,
    DAYS_PER_ACTION,
    KINDS,
    START,
    T95,
    join,
    make_person,
    prepare,
    random_taste,
    table,
)

OUT = Path(__file__).parents[2] / "docs/validation/outfit-beam/results.json"

SEEDS = range(1, 11)
PEOPLE, ACTIONS = 5, 60  # 난수마다 종류별로
FEW = 20  # 모두 계산할 때 부위마다 남기는 후보
BEAMS = (1, 5, 10, 20, 50)
NO_LOOK_AHEAD = "앞보기 빼기"

# 문제 → 고정할 부위, 채울 부위, 난수마다 종류별 사람 수
PROBLEMS = {
    "세 부위": (
        Category.OUTER,
        (Category.TOP, Category.BOTTOM, Category.SHOES),
        PEOPLE,
    ),
    "네 부위": (
        Category.BOTTOM,
        (Category.OUTER, Category.TOP, Category.SHOES, Category.LIP),
        2,
    ),
}
FREE, TIGHT = "예산 없음", "빠듯한 예산"
PRICEY, SPARSE = "빠듯하고 비싼 쪽이 인기", "빠듯하고 인기 기록이 적음"
SITUATIONS = (FREE, TIGHT, PRICEY, SPARSE)
SPARSE_CROWD, SPARSE_ACTIONS = 20, 5

BIG = 10_000
BIG_BEAMS = (10, 20)  # 시작값과 이 실험으로 고른 값
WARM_UP, REQUESTS = 20, 200
CUT_PEOPLE = 20

Options = dict[Category, list[Item]]
# 사람 하나: 가장 높은 점수, 방법마다 찾은 점수와 몇 번째였나
Case = dict[str, Any]


# ---------- 준비 ----------
def fill(session: Session, seed: int) -> tuple[list[UUID], Options]:
    """빈 DB에 상품, 인기, 가상 사용자의 행동과 취향을 넣는다.

    사람들과, 인기 기록이 적을 때 로그인하지 않은 사람이 보는 상품을 돌려준다.
    """
    catalog = prepare(session)
    crowd_taste = random_taste(Random(f"crowd:{seed}"), catalog)
    crowd = [make_person(seed, "crowd", n, catalog, crowd_taste) for n in range(CROWD)]
    for person in crowd:
        person.seen = catalog
    persons = [
        make_person(seed, kind, n, catalog, crowd_taste)
        for n in range(PEOPLE)
        for kind in KINDS
    ]
    join(session, [p.id for p in crowd + persons])
    actions = [[p.act(step) for step in range(1, CROWD_ACTIONS + 1)] for p in crowd]
    few = [row for rows in actions[:SPARSE_CROWD] for row in rows[:SPARSE_ACTIONS]]
    session.execute(insert(Action), few)
    ranking.rebuild(session)
    sparse = options_of(session, None)
    session.execute(delete(Action))
    session.execute(insert(Action), [row for rows in actions for row in rows])
    ranking.rebuild(session)
    session.execute(delete(Action))
    session.execute(
        insert(Action), [p.act(step) for step in range(1, ACTIONS + 1) for p in persons]
    )
    preference.rebuild(session, START + timedelta(days=DAYS_PER_ACTION * ACTIONS))
    return [p.id for p in persons], sparse


def options_of(session: Session, user_id: UUID | None) -> Options:
    """앱이 이 사람에게 쓰는 취향 점수가 붙은, 살 수 있는 상품."""
    found: defaultdict[Category, list[Item]] = defaultdict(list)
    for item, in_stock in compose.load_items(session, user_id, PARTS):
        if in_stock:
            found[item.part].append(item)
    return dict(found)


def pricey(options: Options) -> Options:
    """취향의 절반을 그 부위에서 자기보다 싼 상품의 비율로 바꾼다."""
    prices = {part: sorted(i.price for i in items) for part, items in options.items()}
    return {
        part: [
            item._replace(
                taste=item.taste / 2
                + bisect_left(prices[part], item.price) / len(items) / 2
            )
            for item in items
        ]
        for part, items in options.items()
    }


# ---------- 놓치는 비율 ----------
def every_score(
    pinned: Item, candidates: Mapping[Category, Sequence[Item]], budget: int | None
) -> list[float]:
    """예산 안의 모든 조합의 점수.

    compose.score와 같은 값이다. 어울림이 두 상품씩의 평균이라, 앞 부위까지 더한 것을
    다시 써서 빠르게 낸다. 어울림 방식이 바뀌면(#65) 여기도 바꿔야 한다.
    """
    parts = [candidates[part] for part in PARTS if part in candidates]
    items = [pinned, *(item for part in parts for item in part)]
    pairs = {
        (a.id, b.id): pair_harmony(a.tone, b.tone) * HARMONY_WEIGHT
        for a in items
        for b in items
    }
    size = len(parts) + 1
    tastes = {i.id: i.taste * (1 - HARMONY_WEIGHT) / size for i in items}
    looks: list[tuple[tuple[UUID, ...], int, float]] = [
        ((pinned.id,), pinned.price, tastes[pinned.id])
    ]
    for part in parts:
        looks = [
            (
                (*ids, item.id),
                price + item.price,
                total
                + tastes[item.id]
                + sum([pairs[i, item.id] for i in ids]) / comb(size, 2),
            )
            for ids, price, total in looks
            for item in part
            if budget is None or price + item.price <= budget
        ]
    return [round(total, 9) for _, _, total in looks]


def measure(pinned: Item, options: Options, budget: int | None) -> Case:
    candidates = compose.narrow(options, [pinned], budget, limit=FEW)
    scores = every_score(pinned, candidates, budget)
    best = max(scores)

    def found(beam: int) -> tuple[float, int]:
        """잃은 점수와, 고른 것이 몇 번째로 좋은 코디였는지."""
        score = compose.search([pinned], candidates, budget, beam).score
        # 더한 순서가 달라 마지막 자리가 어긋날 수 있다
        better = sum(other > score + 1e-8 for other in scores)
        return (best - score if better else 0.0, better + 1)

    case: Case = {str(beam): found(beam) for beam in BEAMS}
    # 남은 부위의 취향을 모두 0으로 보면 앞을 보지 않는 것과 같다
    with patch.object(compose, "best_taste", lambda items: lambda money: 0.0):
        case[NO_LOOK_AHEAD] = found(compose.BEAM)
    if budget is None:
        top = [max(items, key=lambda i: i.taste) for items in candidates.values()]
        case["취향 1등만"] = (best - compose.score([pinned, *top]), 0)
    case["벌 수"] = len(compose.compose([pinned], options, budget))
    case["조합 수"] = len(scores)
    tones = [i.tone for items in candidates.values() for i in items if i.tone]
    case["진한 색"] = round(fmean(tone.vivid for tone in tones), 4)
    return case


def run_seed(url: str, seed: int) -> dict[str, list[Case]]:
    """난수마다 DB를 따로 쓴다."""
    engine = create_engine(new_database(url, f"seed_{seed}"))
    cases: defaultdict[str, list[Case]] = defaultdict(list)
    with Session(engine) as session:
        persons, sparse = fill(session, seed)
        for problem, (fixed, parts, people) in PROBLEMS.items():
            for user_id in persons[: people * len(KINDS)]:
                mine = options_of(session, user_id)
                number = Random(f"pin:{user_id}:{problem}").randrange(len(mine[fixed]))
                for situation in SITUATIONS:
                    items = {PRICEY: pricey(mine), SPARSE: sparse}.get(situation, mine)
                    pinned = sorted(items[fixed], key=lambda i: i.id)[number]
                    options = {part: items[part] for part in parts}
                    budget = None if situation == FREE else tight(pinned, options)
                    cases[f"{problem}|{situation}"].append(
                        measure(pinned, options, budget)
                    )
    engine.dispose()
    return dict(cases)


def tight(pinned: Item, options: Options) -> int:
    """가장 싸게 채운 값과, 예산이 없을 때 가장 좋은 코디 값의 한가운데."""
    candidates = compose.narrow(options, [pinned], None, limit=FEW)
    dearest = compose.search([pinned], candidates, None, max(BEAMS)).price
    least = pinned.price + sum(min(i.price for i in o) for o in options.values())
    return (least + dearest) // 2


# ---------- 응답 시간 ----------
def multiply(session: Session, total: int) -> None:
    """상품을 번호와 가격만 바꿔 불린다. 인기는 원래 상품의 것에 흔들림을 준다."""
    rng = Random(67)
    ranks = {row.product_id: row.score for row in session.scalars(select(Ranking))}
    _, products = build()
    rows, sizes, ranked = [], [], []
    for n in range(total - len(products)):
        origin = products[n % len(products)]
        if origin.price is None:
            raise ValueError("가상 입점사 상품은 모두 가격이 있어야 한다")
        new = uuid5(origin.id, f"copy:{n}")
        rows.append(
            {
                "id": new,
                "kind": origin.kind,
                "seller_id": origin.seller_id,
                "brand": origin.brand,
                "name": f"{origin.name} {n}",
                "price": max(1_000, round(origin.price * rng.uniform(0.6, 1.4), -3)),
                "attributes": origin.attributes,
            }
        )
        sizes += [
            {"product_id": new, "size": s.size, "position": s.position, "stock": 5}
            for s in origin.sizes
        ]
        score = round(ranks.get(origin.id, 0) * rng.uniform(0, 1.5))
        ranked.append({"product_id": new, "score": score})
    session.execute(insert(Product), rows)
    session.execute(insert(ProductSize), sizes)
    session.execute(insert(Ranking), ranked)
    session.merge(RankingRun(id=1, computed_at=datetime.now(UTC)))
    session.commit()
    session.execute(text("ANALYZE"))
    session.commit()


def log_in(session: Session, user_id: UUID) -> dict[str, str]:
    """앱이 로그인할 때와 같은 세션을 만들어 쿠키로 돌려준다."""
    response = Response()
    user = session.get_one(User, user_id)
    start_session(session, response, user, None)
    token = response.headers["set-cookie"].split(";")[0].removeprefix(f"{COOKIE}=")
    return {"cookie": f"{COOKIE}={token}"}


def percentiles(times: Sequence[float]) -> dict[str, float]:
    ordered = sorted(times)
    return {
        "p50": round(median(ordered), 1),
        "p95": round(ordered[int(len(ordered) * 0.95) - 1], 1),
        "횟수": len(ordered),
    }


def time_requests(
    session: Session, persons: Sequence[UUID], beams: Sequence[int]
) -> dict[str, Any]:
    """상황을 번갈아 재서, 그때그때의 부하가 한쪽에만 걸리지 않게 한다."""
    client = TestClient(app)
    cookies = [log_in(session, person) for person in persons]
    pants = list(
        session.scalars(
            select(Product.id)
            .where(Product.attributes["category"].astext == Category.BOTTOM.value)
            .order_by(Product.id)
        )
    )
    ways = {
        f"로그인 {beam}": (beam, True) for beam in beams
    } | {"로그인 안 함": (compose.BEAM, False)}  # fmt: skip
    rng = Random(67)
    times: defaultdict[str, list[float]] = defaultdict(list)
    calls = {name: 0 for name in ways}
    first: dict[str, float] = {}
    real = compose.score

    for turn in range(WARM_UP + REQUESTS):
        body = {"pinned": [str(rng.choice(pants))]}
        for name, (beam, member) in ways.items():
            headers = cookies[turn % len(cookies)] if member else {}
            with patch.object(compose, "search", partial(compose.search, beam=beam)):
                start = perf_counter()
                answer = client.post("/api/outfits/compose", json=body, headers=headers)
                took = perf_counter() - start
                assert answer.status_code == 200, answer.text
                first.setdefault("첫 요청", round(1000 * took, 1))
                if turn >= WARM_UP:
                    times[name].append(1000 * took)
                elif turn == 0:  # 점수를 몇 번 계산하는지는 한 번만 따로 센다

                    def counted(*args: Any, name: str = name) -> float:
                        calls[name] += 1
                        return real(*args)

                    with patch.object(compose, "score", counted):
                        client.post("/api/outfits/compose", json=body, headers=headers)
    reading = []
    for person in [*persons, *persons]:
        start = perf_counter()
        products = compose.load_items(session, person, PARTS)
        reading.append(1000 * (perf_counter() - start))
        session.expire_all()
    return {
        "읽은 상품": len(products),
        "읽는 시간": round(median(reading), 1),
        "요청": {
            name: percentiles(found) | {"점수 계산": calls[name]}
            for name, found in times.items()
        },
        **first,
    }


def cut_loss(session: Session, persons: Sequence[UUID]) -> dict[str, Any]:
    """부위마다 100개로 줄일 때와 줄이지 않을 때의 점수 차이. 하의를 고정한다."""
    lost: defaultdict[str, list[float]] = defaultdict(list)
    fixed, parts, _ = PROBLEMS["네 부위"]
    for person in persons[:CUT_PEOPLE]:
        mine = options_of(session, person)
        number = Random(f"cut:{person}").randrange(len(mine[fixed]))
        for situation in (FREE, TIGHT, PRICEY):
            items = pricey(mine) if situation == PRICEY else mine
            pinned = sorted(items[fixed], key=lambda i: i.id)[number]
            options = {part: items[part] for part in parts}
            budget = None if situation == FREE else tight(pinned, options)
            few, all_of_them = (
                compose.search(
                    [pinned], compose.narrow(options, [pinned], budget, limit), budget
                ).score
                for limit in (compose.CANDIDATES, BIG)
            )
            lost[situation].append(all_of_them - few)
    return {
        name: {"평균": round(fmean(v), 5), "최대": round(max(v), 5)}
        for name, v in lost.items()
    }


def machine_load() -> float | None:
    """앞선 1분의 부하. 윈도우에는 이 값이 없다."""
    if sys.platform == "win32":
        return None
    return round(os.getloadavg()[0], 1)


def run_times(url: str) -> dict[str, Any]:
    """다른 일을 함께 돌리지 않고 하나씩 잰다."""
    os.environ["DATABASE_URL"] = new_database(url, "times")
    get_engine.cache_clear()
    result: dict[str, Any] = {
        "기계": f"{platform.machine()} CPU {os.cpu_count()}개",
        "앞선 1분의 부하": machine_load(),
    }
    with Session(get_engine()) as session:
        persons, _ = fill(session, SEEDS[0])
        result["상품 300개"] = time_requests(session, persons, BEAMS)
        multiply(session, BIG)
        preference.rebuild(session, START + timedelta(days=DAYS_PER_ACTION * ACTIONS))
        result["상품 1만 개"] = time_requests(session, persons, BIG_BEAMS)
        result["후보 100개로 줄이며 잃은 점수"] = cut_loss(session, persons)
    get_engine().dispose()
    result["끝날 때의 부하"] = machine_load()
    return result


# ---------- 요약 ----------
def estimate(values: Sequence[float]) -> str:
    """난수들의 평균과 95% 구간의 반쪽 폭(%)."""
    half = T95[len(values)] * stdev(values) / sqrt(len(values))
    return f"{100 * fmean(values):.1f}% ±{100 * half:.1f}"


def by_color(runs: Sequence[Mapping[str, list[Case]]], problem: str) -> str:
    """후보의 색이 진한 절반과 옅은 절반의 놓친 비율. 앱이 쓰는 수로 본다."""
    halves = []
    for situation in (FREE, TIGHT):
        cases = [case for run in runs for case in run[f"{problem}|{situation}"]]
        cases.sort(key=lambda case: case["진한 색"])
        middle = len(cases) // 2
        for way in map(str, BIG_BEAMS):
            pale, vivid = (
                fmean(case[way][1] > 1 for case in half)
                for half in (cases[:middle], cases[middle:])
            )
            halves.append(f"{situation} {way}벌 {pale:.1%} / {vivid:.1%}")
    return f"색이 옅은 절반 / 진한 절반의 놓친 비율: {', '.join(halves)}"


def report(runs: Sequence[Mapping[str, list[Case]]], times: Mapping[str, Any]) -> str:
    out = []
    for problem in PROBLEMS:
        out.append(f"### {problem}\n")
        rows = []
        for situation in SITUATIONS:
            by_seed = [run[f"{problem}|{situation}"] for run in runs]
            for way in (*map(str, BEAMS), NO_LOOK_AHEAD):
                found = [case[way] for cases in by_seed for case in cases]
                missed = [(lost, place) for lost, place in found if place > 1]
                rows.append(
                    [
                        situation,
                        way,
                        estimate(
                            [fmean(case[way][1] > 1 for case in c) for c in by_seed]
                        ),
                        f"{fmean(lost for lost, _ in missed):.4f}" if missed else "-",
                        f"{max(lost for lost, _ in missed):.4f}" if missed else "-",
                        f"{median(place for _, place in missed):.0f}번째"
                        if missed
                        else "-",
                    ]
                )
        out.append(
            table(
                [
                    "상황",
                    "남기는 수",
                    "놓친 비율",
                    "놓쳤을 때 잃은 점수",
                    "가장 많이 잃은 점수",
                    "고른 것의 순위(중앙값)",
                ],
                rows,
            )
        )
        taste = [
            case["취향 1등만"][0] for run in runs for case in run[f"{problem}|{FREE}"]
        ]
        out.append(f"취향 1등만 모으면 평균 {fmean(taste):.4f}점을 잃는다.\n")
        out.append(f"{by_color(runs, problem)}\n")
        full = [
            f"{situation} {fmean(case['벌 수'] == compose.RESULTS for case in cases):.0%}"
            for situation in SITUATIONS
            for cases in [[c for run in runs for c in run[f"{problem}|{situation}"]]]
        ]
        out.append(f"다섯 벌이 다 나온 비율: {', '.join(full)}\n")
    out.append("### 응답 시간(ms)\n")
    out.append(
        table(
            ["", "p50", "p95", "점수 계산"],
            [
                [f"{size}, {name}", *(str(row[k]) for k in ("p50", "p95", "점수 계산"))]
                for size in ("상품 300개", "상품 1만 개")
                for name, row in times[size]["요청"].items()
            ],
        )
    )
    out += [
        f"- {size}: 읽은 상품 {times[size]['읽은 상품']}개, "
        f"읽고 취향 점수를 매기는 시간 {times[size]['읽는 시간']}ms(중앙값), "
        f"첫 요청 {times[size]['첫 요청']}ms"
        for size in ("상품 300개", "상품 1만 개")
    ]
    out += [f"- {name}: {v}" for name, v in times.items() if "상품" not in name]
    return "\n".join(out)


# ---------- 돌리기 ----------
def new_database(url: str, name: str) -> str:
    """표만 만들어 둔 blank를 본떠 DB를 만들고 주소를 돌려준다."""
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name} TEMPLATE blank"))
    engine.dispose()
    new = make_url(url).set(database=name)
    return new.render_as_string(hide_password=False)


def main() -> None:
    os.environ["COOKIE_SECURE"] = "false"
    with PostgresContainer("postgres:18", driver="psycopg") as postgres:
        url = postgres.get_connection_url()
        engine = create_engine(url, isolation_level="AUTOCOMMIT")
        with engine.connect() as connection:
            connection.execute(text("CREATE DATABASE blank"))
        engine.dispose()
        blank = make_url(url).set(database="blank")
        os.environ["DATABASE_URL"] = blank.render_as_string(hide_password=False)
        command.upgrade(Config(Path(__file__).parents[1] / "alembic.ini"), "head")
        get_engine().dispose()  # 연결이 남아 있으면 이 DB를 본떠 만들 수 없다
        with ProcessPoolExecutor(max(1, min(4, (os.cpu_count() or 2) // 2))) as pool:
            runs = list(pool.map(partial(run_seed, url), SEEDS))
        times = run_times(url)

    OUT.parent.mkdir(exist_ok=True)
    saved = {
        "주의": "사람이 아니라 가상 사용자의 결과다. 응답 시간은 잴 때마다 달라 넣지 않는다",
        "놓친 코디": dict(zip(SEEDS, runs, strict=True)),
    }
    OUT.write_text(
        json.dumps(saved, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    print(report(runs, times))


if __name__ == "__main__":
    main()
