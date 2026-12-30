"""무신사·에이블리 공개 상품 페이지를 읽어 실제 상품을 등록한다.

로컬에서 python -m app.catalog.marketplace outer <주소> <주소> ... 를 실행한다.
상품 사진은 상세 페이지의 og:image 링크로 보관한다.
"""

import argparse
import csv
import re
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.catalog.virtual import lab
from app.contract import (
    Attributes,
    Category,
    Color,
    ColorName,
    Fit,
    Gender,
    Material,
    ProductKind,
)
from app.db import get_engine

if TYPE_CHECKING:
    from playwright.sync_api import Page

LABELS = {"musinsa": "무신사", "ably": "에이블리"}
PAGE = {
    "www.musinsa.com": ("musinsa", r"/products/(\d+)/?"),
    "m.a-bly.com": ("ably", r"/goods/(\d+)(?:/install)?/?"),
    "mobile.a-bly.com": ("ably", r"/goods/(\d+)/?"),
}


# 상품명에 적힌 색. 판매자는 색을 "(Beige)", "[브라운]", "베이지_DLS3"처럼 적는다
COLORS = {
    ColorName.BLACK: r"블랙|검정|\bblack\b",
    ColorName.WHITE: r"화이트|흰색|아이보리|\bwhite\b|\bivory\b",
    ColorName.GRAY: r"그레이|회색|차콜|\bgr[ae]y\b|\bcharcoal\b",
    ColorName.BEIGE: r"베이지|\bbeige\b",
    ColorName.BROWN: r"브라운|갈색|\bbrown\b",
    ColorName.KHAKI: r"카키|올리브|\bkhaki\b|\bolive\b",
    ColorName.NAVY: r"네이비|남색|\bnavy\b",
    ColorName.BLUE: r"블루(?!종)|파랑|\bblue\b",
    ColorName.GREEN: r"그린|초록|\bgreen\b",
    ColorName.YELLOW: r"옐로|노랑|\byellow\b",
    ColorName.ORANGE: r"오렌지|주황|\borange\b",
    ColorName.RED: r"(?<![스트])레드|빨강|\bred\b",
    ColorName.PINK: r"핑크|분홍|\bpink\b",
    ColorName.PURPLE: r"퍼플|보라|\bpurple\b",
}


def color_in(name: str) -> Color | None:
    """상품명에 색이 하나만 적혀 있을 때만 읽는다. 여럿이면 어느 것인지 모른다."""
    # "MDOP024BEIGE", "SKIRT_navy"처럼 붙은 영어도 낱말로 본다
    text = re.sub(r"[\d_]", " ", name)
    found = [c for c, words in COLORS.items() if re.search(words, text, re.IGNORECASE)]
    return lab(found[0]) if len(found) == 1 else None


# 상품명에 적힌 성별. "맨투맨"의 "맨"은 성별이 아니다
UNISEX = r"공용|유니섹스|남녀|\bunisex\b"
SIDES = {
    Gender.FEMALE: r"여성|여자|우먼|레이디|\bwom[ae]n(?:'?s)?\b|\bladies\b",
    Gender.MALE: r"남성|남자|(?<!우)맨즈|\bm[ae]n(?:'?s)?\b",
}


def gender_in(name: str) -> Gender:
    """판매자가 상품명에 적은 성별만 읽는다. 안 적었거나 둘 다 있으면 모르는 것이다."""
    if re.search(UNISEX, name, re.IGNORECASE):
        return Gender.UNISEX
    found = [g for g, words in SIDES.items() if re.search(words, name, re.IGNORECASE)]
    return found[0] if len(found) == 1 else Gender.UNKNOWN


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
        attributes=Attributes(category=category, color=color_in(name)),
    )


def keep_known(old: Product, item: Product) -> None:
    """새 자료에 없는 값은 전에 확인한 값을 남긴다. 수집처마다 읽는 항목이 다르다."""
    item.brand = item.brand or old.brand
    item.description = item.description or old.description
    if item.gender in (None, Gender.UNKNOWN):
        item.gender = old.gender
    # 가격을 못 읽었다고 알던 가격을 지우지 않는다. 화면이 "언제 본 가격"이라고 말하므로
    # 날짜도 그 가격을 본 날로 둔다
    if item.price is None and old.price is not None:
        item.price, item.fetched_on = old.price, old.fetched_on
    # 판매가가 옛 정가보다 오르면 그 정가는 이제 맞지 않는다
    if item.list_price is None and (old.list_price or 0) >= (item.price or 0):
        item.list_price = old.list_price
    if item.attributes.category == old.attributes.category:
        # 태깅이 붙인 속성도 남긴다
        new = item.attributes
        found = {name: getattr(new, name) for name in Attributes.model_fields}
        item.attributes = old.attributes.model_copy(
            update={name: value for name, value in found.items() if value}
        )


def register(session: Session, item: Product, *, commit: bool = True) -> UUID:
    if not item.detail_image_urls:
        raise ValueError("상세 이미지가 없습니다")
    old = session.get(Product, item.id, populate_existing=item not in session)
    if old is not None and old is not item:
        keep_known(old, item)
    if item.gender in (None, Gender.UNKNOWN):
        item.gender = gender_in(item.name)
    statement = insert(Product).values(
        id=item.id,
        kind=item.kind,
        source=item.source,
        source_url=item.source_url,
        fetched_on=item.fetched_on,
        gender=item.gender,
        name=item.name,
        image_url=item.image_url,
        price=item.price,
        list_price=item.list_price,
        brand=item.brand,
        description=item.description or "",
        detail_image_urls=item.detail_image_urls,
        attributes=item.attributes,
    )
    new = statement.excluded
    session.execute(
        statement.on_conflict_do_update(
            index_elements=[Product.id],
            set_={
                "gender": new.gender,
                "name": new.name,
                "brand": new.brand,
                "description": new.description,
                "image_url": new.image_url,
                "price": new.price,
                "list_price": new.list_price,
                "detail_image_urls": new.detail_image_urls,
                "fetched_on": new.fetched_on,
                "attributes": new.attributes,
            },
        )
    )
    if commit:
        session.commit()
    return item.id


def fill_genders(session: Session) -> int:
    """이미 등록한 상품 가운데 성별을 모르는 것을 상품명으로 채운다."""
    unknown = session.scalars(
        select(Product).where(
            Product.source.in_(tuple(LABELS)), Product.gender == Gender.UNKNOWN
        )
    ).all()
    for item in unknown:
        item.gender = gender_in(item.name)
    session.commit()
    return sum(item.gender is not Gender.UNKNOWN for item in unknown)


class KnownRow(BaseModel):
    """이미 등록한 상품의 빈 값을 채울 한 줄. 모르는 칸은 비운다."""

    model_config = ConfigDict(extra="ignore")
    source: str
    source_product_id: str
    source_url: str
    fetched_on: date  # 이 값을 본 날
    price: int | None = Field(default=None, gt=0)
    list_price: int | None = Field(default=None, gt=0)
    gender: Gender = Gender.UNKNOWN

    @field_validator("price", "list_price", mode="before")
    @classmethod
    def blank(cls, value: Any) -> Any:
        return None if value == "" else value

    def key(self) -> UUID:
        """공급처, 상품 번호, 주소가 한 상품을 가리킬 때만 그 상품의 번호를 준다."""
        source, original = canonical(self.source_url)
        if source != self.source or not re.search(
            rf"/{re.escape(self.source_product_id)}(/|$)", original
        ):
            raise ValueError(f"공급처, 번호, 주소가 서로 다릅니다: {self.source_url}")
        if self.list_price and self.list_price < (self.price or 0):
            raise ValueError(f"정가가 판매가보다 낮습니다: {self.source_url}")
        return uuid5(NAMESPACE_URL, original)


class Filled(NamedTuple):
    prices: int  # 가격을 채운 상품
    genders: int  # 성별을 채운 상품
    different: int  # 이미 다른 가격을 알아서 그대로 둔 상품
    missing: int  # 파일에만 있고 등록되지 않은 상품


def fill_known(session: Session, path: Path) -> Filled:
    """이미 등록한 상품의 빈 가격과 모르는 성별만 채운다.

    상품을 새로 넣거나 지우지 않고, 아는 값과 재고는 바꾸지 않는다.
    """
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = [KnownRow.model_validate(row) for row in csv.DictReader(file)]
    known = {row.key(): row for row in rows}
    if len(known) != len(rows):
        raise ValueError("같은 상품이 파일에 두 번 들어 있습니다")
    prices = genders = different = 0
    products = session.scalars(select(Product).where(Product.id.in_(known))).all()
    for item in products:
        row = known[item.id]
        if item.source != row.source or not item.source_url:
            raise ValueError(f"등록된 상품의 공급처가 다릅니다: {row.source_url}")
        if canonical(item.source_url) != canonical(row.source_url):
            raise ValueError(f"등록된 상품의 주소가 다릅니다: {row.source_url}")
        if item.price is None and row.price is not None:
            item.price, item.list_price = row.price, row.list_price
            item.fetched_on = row.fetched_on
            prices += 1
        elif row.price is not None and item.price != row.price:
            different += 1
        if item.gender is Gender.UNKNOWN and row.gender is not Gender.UNKNOWN:
            item.gender = row.gender
            genders += 1
    session.commit()
    return Filled(prices, genders, different, len(known) - len(products))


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
        print("기존 제목·대표 이미지·가격·브랜드 유지, 상세 이미지만 갱신", flush=True)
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
    """수집한 네 항목과 식별·분류 정보를 옮긴다. 나머지는 확인했을 때만 채운다."""

    model_config = ConfigDict(extra="forbid")
    source_url: str
    category: Category
    fetched_on: date
    name: str = Field(min_length=1)
    image_url: str
    price: int = Field(gt=0)
    detail_image_urls: list[str] = Field(min_length=1)
    brand: str | None = None
    list_price: int | None = Field(default=None, gt=0)
    description: str = ""
    materials: tuple[Material, ...] = ()
    fit: Fit | None = None
    gender: Gender = Gender.UNKNOWN  # 상품 페이지에 적힌 것만

    def to_product(self) -> Product:
        source, original = canonical(self.source_url)
        for url in [self.image_url, *self.detail_image_urls]:
            parts = urlsplit(url)
            if parts.scheme != "https" or not parts.hostname or parts.username:
                raise ValueError("이미지 주소는 HTTPS여야 합니다")
        if not self.name.strip() or self.image_url in self.detail_image_urls:
            raise ValueError("상품명 또는 상세 이미지가 올바르지 않습니다")
        if self.list_price is not None and self.list_price < self.price:
            raise ValueError("정가가 판매가보다 낮습니다")
        return Product(
            id=uuid5(NAMESPACE_URL, original),
            source=source,
            source_url=original,
            fetched_on=self.fetched_on,
            kind=ProductKind.REAL,
            gender=self.gender,
            name=self.name,
            image_url=self.image_url,
            price=self.price,
            detail_image_urls=list(dict.fromkeys(self.detail_image_urls)),
            brand=self.brand,
            list_price=self.list_price,
            description=self.description,
            attributes=Attributes(
                category=self.category,
                color=color_in(self.name),
                materials=self.materials,
                fit=self.fit,
            ),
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
                "brand": row.brand,
                "list_price": row.list_price,
                "description": row.description,
                "materials": row.attributes.materials,
                "fit": row.attributes.fit,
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
    options.add_argument("--genders", action="store_true", help="성별 채우기")
    options.add_argument("--fill", type=Path, help="CSV로 빈 가격과 성별 채우기")
    parser.add_argument("category", type=Category, nargs="?")
    parser.add_argument("urls", nargs="*")
    args = parser.parse_args()
    if args.export or args.input_file or args.genders or args.fill:
        if args.category or args.urls:
            parser.error("파일 작업에는 상품 주소를 함께 넣지 않습니다")
        with Session(get_engine()) as session:
            if args.fill:
                done = fill_known(session, args.fill)
                print(
                    f"가격 {done.prices}개, 성별 {done.genders}개 채움. "
                    f"다른 가격이 있어 그대로 둔 것 {done.different}개, "
                    f"등록되지 않은 것 {done.missing}개"
                )
                return
            if args.genders:
                count = fill_genders(session)
            elif args.export:
                count = export_catalog(session, args.export)
            else:
                count = import_catalog(session, args.input_file)
            print(f"상품 {count}개 처리")
        return
    if not args.category or not args.urls:
        parser.error(
            "상품 분류와 주소, --export, --import, --fill, --genders 중 하나를 주세요"
        )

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
