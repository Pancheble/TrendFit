"""무신사·에이블리 공개 상품 페이지를 읽어 실제 상품을 등록한다.

로컬에서 python -m app.catalog.marketplace outer <주소> <주소> ... 를 실행한다.
상품 사진은 상세 페이지의 og:image 링크로 보관한다.
"""

import argparse
import re
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.contract import Attributes, Category, Gender, ProductKind
from app.db import get_engine

if TYPE_CHECKING:
    from playwright.sync_api import Page

LABELS = {"musinsa": "무신사", "ably": "에이블리"}
PAGE = {
    "www.musinsa.com": ("musinsa", r"/products/(\d+)/?"),
    "m.a-bly.com": ("ably", r"/goods/(\d+)(?:/install)?/?"),
    "mobile.a-bly.com": ("ably", r"/goods/(\d+)/?"),
}


def canonical(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc not in PAGE:
        raise ValueError("무신사 또는 에이블리 상품 주소가 필요합니다")
    source, pattern = PAGE[parts.netloc]
    match = re.fullmatch(pattern, parts.path)
    if not match:
        raise ValueError("상품 번호를 찾을 수 없습니다")
    path = (
        f"/products/{match[1]}" if source == "musinsa" else f"/goods/{match[1]}/install"
    )
    host = "m.a-bly.com" if source == "ably" else parts.netloc
    return source, f"https://{host}{path}"


def won(raw: str) -> int | None:
    value = raw.replace(",", "").strip()
    return int(value) if value.isdecimal() and int(value) > 0 else None


def product(
    url: str, category: Category, meta: dict[str, str], text: str, images: list[str]
) -> Product:
    source, original = canonical(url)
    name = meta.get("og:title", "").strip()
    photo = meta.get("og:image", "").strip()
    if not name or urlsplit(photo).scheme != "https" or not urlsplit(photo).hostname:
        raise ValueError("상품명이나 대표 이미지 주소가 없습니다")
    price = None
    if source == "musinsa":
        name = name.split(" - ", 1)[0].removesuffix(" | 무신사")
        if meta.get("product:price:currency") == "KRW":
            price = won(meta.get("product:price:amount", ""))
    else:
        # 같은 마켓의 추천 상품 가격이 섞이지 않도록 첫 상품명 바로 다음 값만 본다.
        _, found, after = text.partition(name)
        if found:
            match = re.match(r"\s*([\d,]+)\s*원(?:\s*\d+%\s*([\d,]+)\s*원)?", after)
            if match:
                price = won(match[2] or match[1])
    details = [image for image in images if image != photo]
    return Product(
        id=uuid5(NAMESPACE_URL, original),
        source=source,
        source_url=original,
        fetched_on=date.today(),
        kind=ProductKind.REAL,
        name=name,
        image_url=photo,
        price=price,
        detail_image_urls=details,
        attributes=Attributes(category=category),
    )


def register(session: Session, item: Product, *, commit: bool = True) -> UUID:
    if not item.detail_image_urls:
        raise ValueError("상세 이미지가 없습니다")
    statement = insert(Product).values(
        id=item.id,
        kind=item.kind,
        source=item.source,
        source_url=item.source_url,
        fetched_on=item.fetched_on,
        name=item.name,
        image_url=item.image_url,
        price=item.price,
        detail_image_urls=item.detail_image_urls,
        attributes=item.attributes,
        gender=item.gender,
    )
    new = statement.excluded
    session.execute(
        statement.on_conflict_do_update(
            index_elements=[Product.id],
            set_={
                "name": new.name,
                "brand": None,
                "image_url": new.image_url,
                "price": new.price,
                "list_price": None,
                "detail_image_urls": new.detail_image_urls,
                "fetched_on": new.fetched_on,
                # 페이지를 다시 읽을 때는 성별을 모른다. 알던 값을 지우지 않는다
                "gender": func.coalesce(new.gender, Product.gender),
            },
        )
    )
    if commit:
        session.commit()
    return item.id


def open_page(page: "Page", url: str) -> None:
    response = page.goto(url, wait_until="domcontentloaded", timeout=30000)
    if not response or not response.ok:
        raise ValueError(f"HTTP {response.status if response else '응답 없음'}")
    if canonical(page.url) != canonical(url):
        raise ValueError("다른 상품으로 이동했습니다")


def read(
    page: "Page", url: str, category: Category, previous: Product | None = None
) -> Product:
    source, original = canonical(url)
    try:
        open_page(page, original)
    except ValueError:
        if source != "ably" or previous is None:
            raise
        # 이미 확인한 상품은 공개 상세 페이지에서 사진만 갱신할 수 있다.
        images = ably_images(page, original, previous.name)
        previous.detail_image_urls = [
            image for image in images if image != previous.image_url
        ]
        previous.brand = None
        previous.list_price = None
        print("기존 제목·대표 이미지·가격 유지, 상세 이미지만 갱신", flush=True)
        return previous
    meta = {}
    for key in (
        "og:title",
        "og:image",
        "product:price:amount",
        "product:price:currency",
    ):
        field = page.locator(f'meta[property="{key}"]').first
        if field.count():
            meta[key] = field.get_attribute("content") or ""
    text = ""
    if source == "ably":
        title = meta.get("og:title", "")
        if not title:
            raise ValueError("상품명이 없습니다")
        page.get_by_text(title, exact=True).first.wait_for(
            state="attached", timeout=10000
        )
        text = page.locator("body").inner_text()
        images = ably_images(page, original, title)
    else:
        images = gallery_images(page, 'img[alt^="content-img-"]')
    return product(original, category, meta, text, images)


def ably_images(page: "Page", original: str, title: str) -> list[str]:
    mobile = original.replace("m.a-bly.com", "mobile.a-bly.com").removesuffix(
        "/install"
    )
    open_page(page, mobile)
    actual = page.locator('meta[property="og:title"]').first.get_attribute("content")
    if not actual or actual.removesuffix(" - 에이블리").strip() != title:
        raise ValueError("상세 페이지 상품명이 다릅니다")
    return gallery_images(page, ".goods-content-html img")


def gallery_images(page: "Page", selector: str) -> list[str]:
    gallery = page.locator(selector)
    gallery.first.wait_for(state="attached", timeout=10000)
    images: list[str] = gallery.evaluate_all("""els => els.map(img => {
        const src = img.getAttribute("data-src") || img.getAttribute("src");
        return src ? new URL(src, document.baseURI).href : "";
    })""")
    return [
        url
        for url in dict.fromkeys(images)
        if urlsplit(url).scheme == "https" and urlsplit(url).hostname
    ]


class CatalogEntry(BaseModel):
    """수집한 네 항목과 상품 식별·분류에 필요한 정보만 옮긴다."""

    model_config = ConfigDict(extra="forbid")
    source_url: str
    category: Category
    fetched_on: date
    name: str = Field(min_length=1)
    image_url: str
    price: int = Field(gt=0)
    detail_image_urls: list[str] = Field(min_length=1)
    gender: Gender | None = None

    def to_product(self) -> Product:
        source, original = canonical(self.source_url)
        for url in [self.image_url, *self.detail_image_urls]:
            parts = urlsplit(url)
            if parts.scheme != "https" or not parts.hostname or parts.username:
                raise ValueError("이미지 주소는 HTTPS여야 합니다")
        if not self.name.strip() or self.image_url in self.detail_image_urls:
            raise ValueError("상품명 또는 상세 이미지가 올바르지 않습니다")
        return Product(
            id=uuid5(NAMESPACE_URL, original),
            source=source,
            source_url=original,
            fetched_on=self.fetched_on,
            kind=ProductKind.REAL,
            name=self.name,
            image_url=self.image_url,
            price=self.price,
            detail_image_urls=list(dict.fromkeys(self.detail_image_urls)),
            attributes=Attributes(category=self.category),
            gender=self.gender,
        )


CATALOG = TypeAdapter(list[CatalogEntry])


def export_catalog(session: Session, path: Path) -> int:
    rows = session.scalars(
        select(Product)
        .where(
            Product.source.in_(tuple(LABELS)),
            Product.image_url.is_not(None),
            Product.price.is_not(None),
            Product.detail_image_urls != [],
        )
        .order_by(Product.source_url)
    )
    entries = [
        CatalogEntry.model_validate(
            {
                "source_url": row.source_url,
                "category": row.attributes.category,
                "fetched_on": row.fetched_on,
                "name": row.name,
                "image_url": row.image_url,
                "price": row.price,
                "detail_image_urls": row.detail_image_urls,
                "gender": row.gender,
            }
        )
        for row in rows
    ]
    path.write_bytes(CATALOG.dump_json(entries, indent=2))
    return len(entries)


def import_catalog(session: Session, path: Path) -> int:
    entries = CATALOG.validate_json(path.read_bytes())
    items = [entry.to_product() for entry in entries]
    if len({item.id for item in items}) != len(items):
        raise ValueError("같은 상품이 파일에 두 번 들어 있습니다")
    with session.begin():
        for item in items:
            register(session, item, commit=False)
    return len(items)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--export", type=Path)
    options.add_argument("--import", dest="input_file", type=Path)
    parser.add_argument("category", type=Category, nargs="?")
    parser.add_argument("urls", nargs="*")
    args = parser.parse_args()
    if args.export or args.input_file:
        if args.category or args.urls:
            parser.error("파일 작업에는 상품 주소를 함께 넣지 않습니다")
        with Session(get_engine()) as session:
            count = (
                export_catalog(session, args.export)
                if args.export
                else import_catalog(session, args.input_file)
            )
            print(f"상품 {count}개 처리")
        return
    if not args.category or not args.urls:
        parser.error("상품 분류와 주소 또는 --export/--import 파일을 지정하세요")

    from playwright.sync_api import Error, sync_playwright

    with sync_playwright() as playwright, Session(get_engine()) as session:
        browser = playwright.chromium.launch(headless=False)
        try:
            page = browser.new_page()
            for url in args.urls:
                try:
                    _, original = canonical(url)
                    previous = session.get(Product, uuid5(NAMESPACE_URL, original))
                    item = read(page, url, args.category, previous)
                    print(
                        register(session, item),
                        item.source,
                        item.name,
                        item.price,
                        len(item.detail_image_urls),
                        flush=True,
                    )
                except (ValueError, Error) as error:
                    print(url, str(error).splitlines()[0], flush=True)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
