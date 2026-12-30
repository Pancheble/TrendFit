"""입혀 볼 때 쓸 상품 사진을 받아 둔다. 준비한 상품만 입어 볼 수 있다.

    python -m app.catalog.fitting --choices 고른사진.csv   사람이 고른 사진
    python -m app.catalog.fitting --main                   남은 상품은 대표 사진으로

CSV의 칸은 source_url, image_url, file이다. image_url은 그 상품의 대표 사진이나 상세
사진이어야 한다. file에 이미 받아 둔 파일을 적으면 다시 받지 않는다. top은 위에서 몇 %까지
쓸지다. 입은 사진을 그대로 쓰면 신발까지 따라와 입히니 신발 위에서 자른다(2026-12-30 확인).
원래 사진은 그대로 두고 자른 사진을 따로 둔다.

받은 사진은 레포에 없고(data/photos/outside/), 사진을 써도 되는지는 따로 확인한다.
"""

import argparse
import csv
import logging
import time
from io import BytesIO
from pathlib import Path
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.parse import urlsplit

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.models import TRYABLE, Product
from app.catalog.photos import PHOTOS, PHOTOS_URL, fetch, local, save
from app.contract import ProductKind
from app.db import get_engine
from app.tryon.storage import clean

# 자동으로 받아도 되는지 확인한 사진 서버(2026-12-29). 나머지는 파일을 직접 준다
SERVERS = {"image.msscdn.net", "image.musinsa.com"}
MIN_SIDE = 400  # 이보다 작으면 무늬와 글자가 뭉개진다. 재지 않고 정한 시작값이다
PAUSE = 1.0  # 한 장 받고 쉬는 초


class Refused(Exception):
    """사진 서버가 거절했다. 다른 사진도 더 부탁하지 않는다."""


class Wanted(NamedTuple):
    product: Product
    url: str
    file: Path | None = None
    top: int | None = None  # 위에서 몇 %까지 쓸지. 없으면 다 쓴다


def check(raw: bytes) -> bytes:
    """입힐 수 있는 사진인지 보고 부가 정보를 뺀 JPEG로 만든다."""
    data = clean(raw)
    with Image.open(BytesIO(data)) as image:
        short, long = sorted(image.size)
    if long > short * 3:
        raise ValueError("너무 긴 사진이다. 상세 설명을 이어 붙인 그림일 수 있다")
    if short < MIN_SIDE:
        raise ValueError(f"사진이 작다({short}px)")
    return data


def cut(url: str, top: int) -> Path:
    """받아 둔 사진의 위에서 top%만 남긴 사진. 원래 사진 옆에 따로 둔다."""
    name = f"{url}#top={top}"
    with Image.open(BytesIO(local(url).read_bytes())) as image:
        part = image.convert("RGB").crop((0, 0, image.width, image.height * top // 100))
    out = BytesIO()
    part.save(out, "JPEG", quality=95)
    save(name, check(out.getvalue()))
    return local(name)


def prepare(wanted: Wanted) -> str | None:
    """사진 하나를 준비하고 상품에 적는다. 실패하면 이유를 돌려준다."""
    product, url, file, top = wanted
    if url not in (product.image_url, *product.detail_image_urls):
        return "이 상품의 사진 주소가 아니다"
    path = local(url)
    if url.startswith("https://") and (file or not path.is_file()):
        if file is None and urlsplit(url).hostname not in SERVERS:
            return "받아도 되는지 확인하지 않은 서버다. 파일을 직접 준다"
        try:
            data = check(file.read_bytes() if file else fetch(url))
        except HTTPError as error:
            if error.code in (401, 403, 429):
                raise Refused(f"HTTP {error.code}: {url}") from error
            return f"HTTP {error.code}"
        except (OSError, ValueError) as error:
            return f"{type(error).__name__}: {error}"[:200]
        save(url, data)
        if file is None:
            time.sleep(PAUSE)
    elif not path.is_file():
        return "파일이 없다"
    if top is not None:
        if not url.startswith("https://") or not 1 <= top <= 100:
            return "top은 바깥 사진에만 1~100으로 적는다"
        try:
            path = cut(url, top)
        except (OSError, ValueError) as error:
            return f"{type(error).__name__}: {error}"[:200]
    product.fitting_photo = (
        PHOTOS_URL + path.relative_to(PHOTOS).as_posix()
        if url.startswith("https://")
        else url
    )
    return None


def chosen(session: Session, path: Path) -> list[Wanted]:
    found = []
    with path.open(encoding="utf-8-sig", newline="") as lines:
        for row in csv.DictReader(lines):
            product = session.scalar(
                select(Product).where(Product.source_url == row["source_url"])
            )
            if product is None:
                raise ValueError(f"등록하지 않은 상품이다: {row['source_url']}")
            file = path.parent / row["file"] if row.get("file") else None
            top = int(row["top"]) if row.get("top") else None
            found.append(Wanted(product, row["image_url"], file, top))
    return found


def rest(session: Session) -> list[Wanted]:
    """사진을 아직 고르지 않은 실제 상품. 대표 사진을 그대로 쓴다."""
    products = session.scalars(
        select(Product)
        .where(
            Product.kind == ProductKind.REAL,
            Product.garment_photo.is_(None),
            Product.image_url.is_not(None),
            Product.attributes["category"].astext.in_(sorted(TRYABLE)),
        )
        .order_by(Product.source_url)
    )
    return [Wanted(product, product.image_url or "") for product in products]


def run(session: Session, wanted: list[Wanted]) -> dict[str, str]:
    """준비하지 못한 상품의 주소와 이유."""
    failed = {}
    for one in wanted:
        if reason := prepare(one):
            failed[one.product.source_url or str(one.product.id)] = reason
        session.commit()  # 도중에 멈춰도 받은 만큼 남는다
    return failed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--choices", type=Path)
    which.add_argument("--main", action="store_true")
    args = parser.parse_args()
    with Session(get_engine()) as session:
        wanted = chosen(session, args.choices) if args.choices else rest(session)
        failed = run(session, wanted)
    print(f"입혀 볼 사진: {len(wanted)}개 가운데 {len(wanted) - len(failed)}개 준비")
    for source_url, reason in failed.items():
        print(source_url, reason)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
