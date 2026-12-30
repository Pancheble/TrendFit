"""실제 상품 가져오기: 수집·정리 → 사진 → 중복 제거·등록(화장품은 전성분까지) → 태깅. 이어서 돈다.

    python -m app.catalog.ingest run <공급처>              처음부터
    python -m app.catalog.ingest run <공급처> --from photos 실패한 단계부터
    python -m app.catalog.ingest count                     출처별 수
    python -m app.catalog.ingest pairs                     같은 상품인지 애매한 짝
    python -m app.catalog.ingest same <공급처> <번호> <번호>
    python -m app.catalog.ingest different <공급처> <번호> <번호>
    python -m app.catalog.ingest remove <공급처>            출처 하나를 통째로 내리기

공급처는 sources.py의 이름이다. 받은 파일은 data/<공급처>/에 둔다. 단계마다 저장하고,
다시 돌리면 끝난 것은 건너뛰고 바뀐 상품만 고친다.
"""

import argparse
import shutil
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, date, datetime
from itertools import batched
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import case, delete, func, select, type_coerce, update
from sqlalchemy.dialects.postgresql import JSONB, distinct_on, insert
from sqlalchemy.orm import Session

from app.catalog import duplicates, photos, tagging
from app.catalog.duplicates import Entry
from app.catalog.models import (
    DuplicateReview,
    Product,
    ProductTag,
    SourceItem,
    TagReview,
    TagRun,
)
from app.catalog.sources import SOURCES
from app.catalog.virtual import lab
from app.contract import Attributes, ProductKind
from app.cosmetics import store
from app.cosmetics.store import Label
from app.db import get_engine

STAGES = ("collect", "photos", "register", "tag")
LOCK = 58  # 가져오기끼리만 쓰는 잠금 번호
GONE = "공급처에서 사라짐"


def run(source: str, start: str = STAGES[0]) -> None:
    stages = {
        "collect": collect,
        "photos": get_photos,
        "register": register,
        "tag": lambda *_: print(f"  {tagging.run()}"),
    }
    with get_engine().begin() as lock:
        lock.execute(select(func.pg_advisory_xact_lock(LOCK)))
        for stage in STAGES[STAGES.index(start) :]:
            print(f"[{stage}]", flush=True)
            with Session(get_engine()) as session:
                stages[stage](session, source)
                session.commit()


def collect(session: Session, source: str) -> None:
    """받은 파일을 읽어 정리한다. 전과 달라진 줄만 쓴다."""
    table, read = SOURCES[source].table, SOURCES[source].read
    folder = photos.DATA / source
    fetched_on = max(
        (date.fromtimestamp(f.stat().st_mtime) for f in folder.glob("*.gz")),
        default=None,
    )
    if fetched_on is None:
        raise FileNotFoundError(f"받은 파일이 없다: {folder}")
    before = {
        row.source_id: (row.data, row.dropped)
        for row in session.execute(select(table.source_id, table.data, table.dropped))
    }
    found = {item.source_id: item for item in read(folder)}
    # 덜 받은 파일로 멀쩡한 상품을 지우지 않는다
    if len(found) < len(before) / 2:
        raise ValueError(f"상품이 {len(before)}개에서 {len(found)}개로 줄었다")
    changed = [i for i in found.values() if before.get(i[0]) != (i.data, i.dropped)]
    for part in batched(changed, 1000, strict=False):
        statement = insert(table).values(
            [{**item._asdict(), "fetched_on": fetched_on} for item in part]
        )
        new = statement.excluded
        # 사진이 바뀌었으면 지문을 다시 만든다
        old_photo, new_photo = (
            type_coerce(data, JSONB)["photo"].astext for data in (table.data, new.data)
        )
        session.execute(
            statement.on_conflict_do_update(
                index_elements=[table.source_id],
                set_={
                    "data": new.data,
                    "dropped": new.dropped,
                    "source_url": new.source_url,
                    "fetched_on": new.fetched_on,
                    "signature": case((old_photo == new_photo, table.signature)),
                    "photo_error": None,
                },
            )
        )
    gone = [i for i in before.keys() - found.keys() if before[i][1] != GONE]
    session.execute(
        update(table)
        .where(table.source_id.in_(gone))
        .values(data=None, dropped=GONE, signature=None)
    )
    print(f"  원본 {len(found)}줄, 바뀐 것 {len(changed)}줄, 사라진 것 {len(gone)}줄")


def get_photos(session: Session, source: str) -> None:
    """아직 없는 사진만 받는다. 못 받은 사진은 원인을 남기고 넘어간다.

    공급처에 없다고 답한 사진(404)은 정보가 바뀔 때까지 다시 받지 않는다.
    """
    table = SOURCES[source].table
    waiting: dict[str, tuple[str, list[str]]] = {}
    for source_id, data in session.execute(
        select(table.source_id, table.data).where(
            table.data.is_not(None),
            table.signature.is_(None),
            table.photo_error.is_(None) | table.photo_error.not_like("%Error 404%"),
        )
    ):
        if data and data.photo and data.photo_url:
            waiting.setdefault(data.photo, (data.photo_url, []))[1].append(source_id)
    failed = 0
    for part in batched(waiting.items(), 500, strict=False):
        wanted = [(url, name) for name, (url, _) in part]
        for name, error in photos.download(wanted):
            signature = None if error else photos.signature(name)
            failed += error is not None
            session.execute(
                update(table)
                .where(table.source_id.in_(waiting[name][1]))
                .values(signature=signature, photo_error=error)
            )
        session.commit()
    print(f"  사진 {len(waiting)}장 중 못 받은 것 {failed}장")


def register(session: Session, source: str) -> None:
    """같은 상품을 묶어 상품 하나로 등록한다. 달라진 상품만 고친다."""
    table = SOURCES[source].table
    items: dict[str, SourceItem] = {
        item.source_id: item
        for item in session.scalars(select(table).where(table.data.is_not(None)))
    }
    mine = DuplicateReview.source == source
    decided = {
        (r.one, r.other): bool(r.same)
        for r in session.scalars(
            select(DuplicateReview).where(mine, DuplicateReview.same.is_not(None))
        )
    }
    groups, pairs = duplicates.find(
        source,
        {i: Entry(x.data, x.signature) for i, x in items.items() if x.data},
        decided,
    )
    session.execute(delete(DuplicateReview).where(mine, DuplicateReview.same.is_(None)))
    session.add_all(
        DuplicateReview(source=source, one=one, other=other, reason=reason)
        for (one, other), reason in pairs.items()
    )

    products = {
        p.id: p
        for p in session.scalars(select(Product).where(Product.source == source))
    }
    learned = attributes_to_keep(session, source)
    used: set[UUID] = set()
    owners: list[tuple[SourceItem, UUID]] = []
    labels: dict[UUID, Label] = {}
    added = changed = 0
    for first, members in groups.items():
        rows = [items[i] for i in members]
        # 전에 등록한 상품이 있으면 이어 쓴다. 찜과 고친 속성이 남는다
        known = sorted({r.product_id for r in rows if r.product_id in products} - used)
        product_id = known[0] if known else uuid5(NAMESPACE_URL, f"{source}:{first}")
        # 묶였다가 갈라지면 다른 묶음이 이 id를 쓰고 있을 수 있다
        while not known and (product_id in used or product_id in products):
            product_id = uuid5(product_id, first)
        product = products.get(product_id)
        values = to_product(source, rows, product, learned.get(product_id, set()))
        used.add(product_id)
        if label := to_label(rows):
            labels[product_id] = label
        if product is None:
            session.add(Product(id=product_id, **values))
            added += 1
        elif any(getattr(product, name) != value for name, value in values.items()):
            for name, value in values.items():
                setattr(product, name, value)
            changed += 1
        owners.extend((row, product_id) for row in rows)
    session.flush()  # 상품이 먼저 있어야 가리킬 수 있다
    for row, product_id in owners:
        row.product_id = product_id
    for product_id in products.keys() - used:
        session.delete(products[product_id])
    session.flush()
    relabeled = store.sync(session, source, labels)
    print(
        f"  새 상품 {added}개, 고친 상품 {changed}개, "
        f"뺀 상품 {len(products.keys() - used)}개, 애매한 짝 {len(pairs)}개, "
        f"전성분이 바뀐 상품 {relabeled}개"
    )


def attributes_to_keep(session: Session, source: str) -> dict[UUID, set[str]]:
    """자동 태깅으로 채웠거나 사람이 고친 속성. 공급처 값으로 덮거나 비우지 않는다."""
    keep: dict[UUID, set[str]] = {}
    for query in (
        select(ProductTag.product_id, ProductTag.attribute).where(ProductTag.applied),
        select(TagReview.product_id, TagReview.attribute).where(
            TagReview.resolved_at.is_not(None)
        ),
    ):
        for product_id, attribute in session.execute(
            query.where(
                query.selected_columns.product_id.in_(
                    select(Product.id).where(Product.source == source)
                )
            )
        ):
            keep.setdefault(product_id, set()).add(attribute)
    return keep


def order(row: SourceItem) -> tuple[bool, bool, str]:
    """사진이 있고 영어로 적힌 줄을 대표로 삼는다. 번호 순서라 언제 돌려도 같다."""
    english = row.source_id.endswith((".com", ".co.uk", ".in", ".ca", ".com.au"))
    return row.signature is None, not english, row.source_id


def to_label(rows: list[SourceItem]) -> Label | None:
    """대표 줄의 전성분 원문. 묶인 줄끼리 성분이 다르면 확인하지 못한 것으로 둔다."""
    written = {
        row: row.data.ingredients for row in rows if row.data and row.data.ingredients
    }
    if not written:
        return None
    best = min(written, key=order)
    return Label(
        written[best], store.agree(written.values()), best.source_url, best.fetched_on
    )


def to_product(
    source: str, rows: list[SourceItem], product: Product | None, keep: set[str]
) -> dict[str, Any]:
    best = min(rows, key=order)
    datas = [row.data for row in rows if row.data]
    data = best.data
    assert data
    color = most(d.color for d in datas)
    attributes = Attributes(
        category=data.category,
        color=lab(color) if color else None,
        materials=most(d.materials for d in datas) or (),
        fit=most(d.fit for d in datas),
        pattern=most(d.pattern for d in datas),
    )
    if product:
        kept = {name: getattr(product.attributes, name) for name in keep}
        attributes = attributes.model_copy(update=kept)
    return {
        "kind": ProductKind.REAL,
        "name": data.name,
        "brand": data.brand,
        "description": data.description,
        "image_url": photos.PHOTOS_URL + (data.photo or "") if best.signature else None,
        "detail_image_urls": [photos.PHOTOS_URL + name for name in data.detail_photos],
        "attributes": attributes,
        "source": source,
        "license": SOURCES[source].license,
        "source_url": best.source_url,
        "fetched_on": best.fetched_on,
    }


def most[T](values: Iterable[T | None]) -> T | None:
    found = Counter(v for v in values if v)
    return found.most_common(1)[0][0] if found else None


def decide(session: Session, source: str, one: str, other: str, same: bool) -> None:
    low, high = sorted((one, other))
    pair = session.get(DuplicateReview, (source, low, high))
    if pair is None:
        raise SystemExit("검토 목록에 없는 짝이에요")
    pair.same, pair.resolved_at = same, datetime.now(UTC)
    session.commit()


def remove(session: Session, source: str) -> int:
    """상품, 모은 정보, 사진을 모두 지운다. 다시 넣으려면 파일부터 받는다."""
    removed = session.execute(
        delete(Product).where(Product.source == source).returning(Product.id)
    ).all()
    session.execute(delete(SOURCES[source].table))
    session.execute(delete(DuplicateReview).where(DuplicateReview.source == source))
    session.commit()
    shutil.rmtree(photos.PHOTOS / source, ignore_errors=True)
    return len(removed)


def counts(session: Session) -> dict[str, dict[str, int]]:
    """출처별로 원본 → 중복 제거 뒤 → 태깅 완료 → 검색 가능. 섞어 더하지 않는다."""
    last = (
        select(TagRun.product_id, TagRun.error)
        .ext(distinct_on(TagRun.product_id))
        .order_by(TagRun.product_id, TagRun.id.desc())
        .subquery()
    )

    def shown(*where: Any) -> dict[str, int]:
        total, tagged, photo = session.execute(
            select(
                func.count(),
                func.count().filter(
                    last.c.product_id.is_not(None), last.c.error.is_(None)
                ),
                func.count(Product.image_url),
            )
            .outerjoin(last, last.c.product_id == Product.id)
            .where(*where)
        ).one()
        return {
            "중복 제거 뒤": total,
            "태깅 완료": tagged,
            "검색 가능": total,
            "사진 있음": photo,
        }

    found = {}
    for name, source in SOURCES.items():
        table = source.table
        dropped = session.execute(
            select(table.dropped, func.count())
            .where(table.dropped.is_not(None))
            .group_by(table.dropped)
            .order_by(func.count().desc())
        )
        raw = session.scalar(
            select(func.count())
            .select_from(table)
            .where(table.dropped.is_distinct_from(GONE))
        )
        found[f"실제 상품: {source.label}"] = {
            "원본": raw or 0,
            **{f"  뺀 것: {reason}": count for reason, count in dropped},
            **shown(Product.source == name),
            "애매한 짝": session.scalar(
                select(func.count())
                .select_from(DuplicateReview)
                .where(DuplicateReview.source == name, DuplicateReview.same.is_(None))
            )
            or 0,
        }
    found["가상 입점사 상품"] = shown(Product.kind == ProductKind.VIRTUAL_SELLER)
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description="실제 상품 가져오기")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "remove", "same", "different"):
        command = commands.add_parser(name)
        command.add_argument("source", choices=SOURCES)
        if name == "run":
            command.add_argument(
                "--from", dest="start", choices=STAGES, default="collect"
            )
        elif name != "remove":
            command.add_argument("one")
            command.add_argument("other")
    commands.add_parser("count")
    commands.add_parser("pairs")
    args = parser.parse_args()
    if args.command == "run":
        run(args.source, args.start)
    with Session(get_engine()) as session:
        if args.command == "remove":
            print(f"내린 상품 {remove(session, args.source)}개")
        elif args.command in ("same", "different"):
            decide(session, args.source, args.one, args.other, args.command == "same")
            print("저장했어요. run <공급처> --from register로 반영해요")
        elif args.command == "pairs":
            for pair in session.scalars(
                select(DuplicateReview)
                .where(DuplicateReview.same.is_(None))
                .order_by(DuplicateReview.source, DuplicateReview.one)
            ):
                print(pair.source, pair.one, pair.other, pair.reason, sep="\t")
        else:
            for name, numbers in counts(session).items():
                print(name)
                for label, number in numbers.items():
                    print(f"  {label}: {number:,}")


if __name__ == "__main__":
    main()
