"""확보한 화장품과 성분 이름을 묶은 비율을 센다.

    python -m app.cosmetics.count                         # DB에 든 것을 출처별로
    python -m app.cosmetics.count 덤프.jsonl.gz            # Open Beauty Facts 덤프
    python -m app.cosmetics.count 덤프.jsonl.gz --sample 200 > names.csv
    python -m app.cosmetics.count --graded names.csv      # 사람이 채점한 것

- 덤프의 "성분 입력 완료" 표시는 글이 있다는 뜻일 뿐이라(검수가 아니다) 쓰지 않고,
  우리 사전이 이름을 알아본 정도로 나눠 센다.
- 묶은 비율은 이름을 알아본 비율이고, 맞게 묶은 비율은 사람이 채점해야 나온다.
"""

import argparse
import csv
import gzip
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from pathlib import Path
from random import Random

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cosmetics.models import IngredientList, ProductIngredient
from app.cosmetics.names import read
from app.cosmetics.parse import key
from app.cosmetics.sources import SOURCES
from app.db import get_engine

RIGHT, WRONG = "o", "x"
Names = list[tuple[str, str | None]]  # 적힌 이름과 묶은 결과


def from_dump(path: Path) -> Iterator[Names]:
    """전성분 글이 있는 제품마다 하나씩. 한 줄이 제품 하나인 JSON이다."""
    opened = gzip.open if path.suffix == ".gz" else open
    with opened(path, "rt", encoding="utf-8") as lines:
        for line in lines:
            text = json.loads(line).get("ingredients_text")
            if text and text.strip():
                yield [(row.raw_name, row.ingredient) for row in read(text)]


def from_db(session: Session) -> dict[str, list[Names]]:
    found: defaultdict[str, dict[object, Names]] = defaultdict(dict)
    for product_id, source in session.execute(
        select(IngredientList.product_id, IngredientList.source).where(
            IngredientList.complete
        )
    ):
        found[source][product_id] = []
    for row, source in session.execute(
        select(ProductIngredient, IngredientList.source)
        .join(IngredientList, IngredientList.product_id == ProductIngredient.product_id)
        .where(IngredientList.complete)
    ):
        found[source][row.product_id].append((row.raw_name, row.ingredient))
    return {source: list(products.values()) for source, products in found.items()}


def report(products: Iterable[Names]) -> str:
    total = half = whole = links = known = 0
    unknown: Counter[str] = Counter()
    for names in products:
        found = sum(ingredient is not None for _, ingredient in names)
        total += 1
        links += len(names)
        known += found
        half += bool(names) and found * 2 >= len(names)
        whole += bool(names) and found == len(names)
        unknown.update(key(name) for name, ingredient in names if ingredient is None)
    share = f"{known / links:.1%}" if links else "-"
    often = ", ".join(f"{name}({n:,})" for name, n in unknown.most_common(20))
    return "\n".join(
        [
            f"전성분 글이 있는 제품: {total:,}개",
            f"  이름을 절반 넘게 알아본 제품: {half:,}개",
            f"  이름을 모두 알아본 제품: {whole:,}개 (뺄 성분을 확인할 수 있다)",
            f"상품-성분 연결: {links:,}건",
            f"  묶은 연결: {known:,}건 ({share})",
            f"자주 나오는 모르는 이름: {often or '없음'}",
        ]
    )


def sample(products: Iterable[Names], size: int, seed: int = 68) -> list[list[str]]:
    """묶은 이름을 고르게 뽑아 사람이 채점할 표를 만든다. 같은 이름은 한 번만 나온다."""
    grouped = {(name, ingredient) for names in products for name, ingredient in names}
    rows = sorted((name, found) for name, found in grouped if found)
    return [
        [name, found, ""]
        for name, found in Random(seed).sample(rows, min(size, len(rows)))
    ]


def graded(rows: Iterable[list[str]]) -> str:
    marks = Counter(row[2].strip().lower() for row in rows)
    done = marks[RIGHT] + marks[WRONG]
    if not done:
        return "채점한 줄이 없다. 셋째 칸에 맞으면 o, 틀리면 x를 적는다."
    left = sum(marks.values()) - done
    return f"맞게 묶은 비율: {marks[RIGHT] / done:.1%} ({marks[RIGHT]}/{done}줄)" + (
        f", 채점하지 않은 줄 {left}개" if left else ""
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="화장품과 성분 이름을 센다")
    parser.add_argument("dump", type=Path, nargs="?")
    parser.add_argument("--sample", type=int, metavar="줄 수")
    parser.add_argument("--graded", type=Path, metavar="CSV")
    args = parser.parse_args()
    if args.graded:
        with args.graded.open(encoding="utf-8", newline="") as file:
            print(graded(list(csv.reader(file))[1:]))
    elif args.dump and args.sample:
        out = csv.writer(sys.stdout)
        out.writerow(["적힌 이름", "묶은 결과", "맞음(o/x)"])
        out.writerows(sample(from_dump(args.dump), args.sample))
    elif args.dump:
        print(report(from_dump(args.dump)))
    else:
        with Session(get_engine()) as session:
            for source, products in from_db(session).items():
                print(f"[{SOURCES[source].label}]\n{report(products)}")


if __name__ == "__main__":
    main()
