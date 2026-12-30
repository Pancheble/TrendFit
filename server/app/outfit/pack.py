"""모은 실제 상품과 코디 묶음(ZIP을 푼 폴더)을 등록한다. 이미 있는 것은 바꾸지 않는다.

    python -m app.outfit.pack <폴더> --demo   catalog_demo.json의 상품과 그 상품의 코디
    python -m app.outfit.pack <폴더>          catalog.json 전체와 코디
    python -m app.outfit.pack <폴더> --no-photos   사진은 옮기지 않는다

- 상품은 없는 것만 넣는다. 있는 상품은 모르던 성별, 가격, 색만 채우고 아는 값은
  바꾸지 않는다. 가격을 채우면 그 가격을 본 날과 정가도 함께 적는다.
- 재고는 만들지 않는다. 사이즈가 없는 상품은 재고를 모르는 상품이다.
- 상품과 코디는 한 트랜잭션이다. 어긋나는 것이 있으면 하나도 넣지 않는다.
- 사진은 상품 사진 자리(photos.local)에 둔다. 입혀 볼 사진은 fitting.py로 고른다.
  그 자리의 사진은 주소를 알면 누구나 본다. 배포 서버에서는 --no-photos로 돌린다.
"""

import argparse
import csv
import hashlib
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel, TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.catalog import photos
from app.catalog.fitting import check
from app.catalog.marketplace import CATALOG, LABELS, CatalogEntry, canonical
from app.catalog.models import Product
from app.contract import Gender
from app.db import get_engine
from app.outfit.models import Outfit, OutfitItem


class Known(BaseModel):
    """등록 자료(CatalogEntry)에는 없고 따로 받은 것."""

    source_url: str
    brand: str | None = None
    gender: Gender = Gender.UNKNOWN


class PlannedOutfit(BaseModel):
    id: UUID
    name: str
    position: int
    user_id: None = None  # 회원의 코디는 받지 않는다


class PlannedItem(BaseModel):
    outfit_id: UUID
    position: int
    product_id: UUID


class Added(NamedTuple):
    new: int
    kept: int  # 이미 있어 그대로 둔 것


def read[T](kind: type[T], path: Path) -> T:
    return TypeAdapter(kind).validate_json(path.read_text("utf-8-sig"))


def add_products(
    session: Session, entries: Sequence[CatalogEntry], known: Sequence[Known] = ()
) -> Added:
    more = {canonical(row.source_url)[1]: row for row in known}
    items = {}
    for entry in entries:
        item = entry.to_product()
        if told := more.get(item.source_url or ""):
            item.brand = item.brand or told.brand
            if item.gender is Gender.UNKNOWN:
                item.gender = told.gender
        if item.id in items:
            raise ValueError(f"같은 상품이 두 번 들어 있다: {item.source_url}")
        items[item.id] = item
    # 같은 주소가 다른 번호로 있으면 새로 넣을 때 상품이 둘이 된다
    for row_id, url in session.execute(
        select(Product.id, Product.source_url).where(Product.source.in_(LABELS))
    ):
        expected = url and uuid5(NAMESPACE_URL, canonical(url)[1])
        if expected and expected in items and row_id != expected:
            raise ValueError(f"같은 주소가 다른 번호로 있다: {url} ({row_id})")
    before = session.scalars(select(Product).where(Product.id.in_(items))).all()
    for old in before:
        fill(old, items[old.id])
    kept = {old.id for old in before}
    session.add_all(item for id, item in items.items() if id not in kept)
    session.flush()
    return Added(len(items) - len(kept), len(kept))


def fill(old: Product, new: Product) -> None:
    """먼저 등록한 상품에서 비어 있는 것만 채운다."""
    if old.gender is Gender.UNKNOWN:
        old.gender = new.gender
    if old.price is None:
        old.price, old.list_price = new.price, new.list_price
        old.fetched_on = new.fetched_on
    if old.attributes.color is None and new.attributes.color is not None:
        old.attributes = old.attributes.model_copy(
            update={"color": new.attributes.color}
        )


def add_outfits(
    session: Session, outfits: Sequence[PlannedOutfit], items: Sequence[PlannedItem]
) -> Added:
    """있는 코디 뒤에 순서대로 붙인다."""
    shared = session.scalars(
        select(Outfit)
        .where(Outfit.user_id.is_(None))
        .options(selectinload(Outfit.items))
    ).all()
    before = {outfit.id: outfit for outfit in shared}
    names = {outfit.name: outfit.id for outfit in shared}
    last = session.scalar(
        select(func.max(Outfit.position)).where(Outfit.user_id.is_(None))
    )
    start = 0 if last is None else last + 1
    products = set(
        session.scalars(
            select(Product.id).where(Product.id.in_({i.product_id for i in items}))
        )
    )
    new = 0
    for outfit in sorted(outfits, key=lambda outfit: outfit.position):
        mine = {i.position: i.product_id for i in items if i.outfit_id == outfit.id}
        if not mine or not products.issuperset(mine.values()):
            raise ValueError(f"상품이 없는 코디다: {outfit.name}")
        if names.get(outfit.name, outfit.id) != outfit.id:
            raise ValueError(f"같은 이름의 다른 코디가 있다: {outfit.name}")
        if old := before.get(outfit.id):
            if {i.position: i.product_id for i in old.items} != mine:
                raise ValueError(f"같은 번호인데 상품이 다른 코디다: {outfit.name}")
            continue
        session.add(
            Outfit(
                id=outfit.id,
                name=outfit.name,
                position=start + new,
                items=[OutfitItem(position=p, product_id=i) for p, i in mine.items()],
            )
        )
        new += 1
    session.flush()
    return Added(new, len(outfits) - new)


def store_photos(
    session: Session, folder: Path, entries: Sequence[CatalogEntry]
) -> dict[str, str]:
    """묶음의 사진을 상품 사진 자리에 둔다. 두지 못한 파일과 이유를 돌려준다.

    등록된 상품의 주소와 견준다. 먼저 있던 상품은 묶음과 사진 주소가 다를 수 있다.
    """
    ids = [entry.to_product().id for entry in entries]
    urls = {
        product.id: {product.image_url, *product.detail_image_urls}
        for product in session.scalars(select(Product).where(Product.id.in_(ids)))
    }
    failed = {}
    with (folder / "image_manifest.csv").open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            wanted = urls.get(UUID(row["product_id"]))
            if wanted is None:
                continue  # 이번에 등록하는 상품이 아니다
            if row["source_url"] not in wanted:
                failed[row["path"]] = "상품 정보에 없는 사진 주소다"
                continue
            if photos.local(row["source_url"]).is_file():
                continue
            path = (folder / row["path"]).resolve()
            try:
                if not path.is_relative_to(folder.resolve()):
                    raise ValueError("묶음 밖의 파일이다")
                raw = path.read_bytes()
                if hashlib.sha256(raw).hexdigest() != row["sha256"]:
                    raise ValueError("파일이 목록의 지문과 다르다")
                photos.save(row["source_url"], check(raw))
            except (OSError, ValueError) as error:
                failed[row["path"]] = f"{type(error).__name__}: {error}"[:200]
    return failed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--no-photos", action="store_true")
    args = parser.parse_args()
    folder: Path = args.folder
    name = "catalog_demo.json" if args.demo else "catalog.json"
    entries = CATALOG.validate_json((folder / name).read_text("utf-8-sig"))
    known = read(list[Known], folder / "product_metadata.json")
    outfits = read(list[PlannedOutfit], folder / "outfits.json")
    items = read(list[PlannedItem], folder / "outfit_items.json")
    with Session(get_engine()) as session, session.begin():
        products = add_products(session, entries, known)
        looks = add_outfits(session, outfits, items)
        session.flush()
        failed = {} if args.no_photos else store_photos(session, folder, entries)
    print(f"상품: {products.new}개 등록, {products.kept}개는 이미 있어 그대로 둠")
    print(f"코디: {looks.new}개 등록, {looks.kept}개는 이미 있어 그대로 둠")
    print(f"저장소에 두지 못한 사진 {len(failed)}장")
    for path, why in failed.items():
        print(" ", path, why)


if __name__ == "__main__":
    main()
