"""사람이 브라우저에서 저장한 무신사·에이블리 상품 페이지(.mhtml)를 읽는다.

두 사이트는 자동 접속을 막는다. 그래서 여기서는 사이트에 요청하지 않고, 사람이 열어
보고 저장한 파일만 읽는다. 사진도 그 파일 안에 든 것만 쓴다. 파일에 없는 값은
지어내지 않고 None이나 빈 목록으로 둔다.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from email import message_from_bytes, policy
from html.parser import HTMLParser
from itertools import pairwise
from urllib.parse import urljoin, urlsplit

from app.catalog.marketplace import canonical, product, won
from app.catalog.models import Measurements, Product
from app.contract import Category, Fit, Gender, Material

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta"}
VOID |= {"source", "track", "wbr"}
BLOCK = {"p", "div", "li", "ul", "tr", "td", "th", "dt", "dd", "br", "section"}
BLOCK |= {"h1", "h2", "h3", "h4", "table", "button", "a", "article", "header"}
# 둘레로 적힌 값은 단면이 아니라서 옮기지 않는다
MEASURES = {
    "총장": "length",
    "총기장": "length",
    "어깨너비": "shoulder",
    "어깨단면": "shoulder",
    "가슴단면": "chest",
    "소매길이": "sleeve",
    "허리단면": "waist",
    "엉덩이단면": "hip",
    "허벅지단면": "thigh",
    "밑위": "rise",
    "밑위길이": "rise",
}
MATERIALS = {
    Material.COTTON: r"(?<![가-힣])면(?![가-힣])|코튼|cotton",
    Material.LINEN: r"린넨|리넨|linen",
    Material.WOOL: r"(?<![가-힣])(?:울|양모|모)(?![가-힣])|wool",
    Material.DENIM: r"데님|denim",
    Material.LEATHER: r"소가죽|양가죽|천연\s*가죽",
    Material.FAUX_LEATHER: r"합성\s*가죽|인조\s*가죽|합성\s*피혁",
    Material.POLYESTER: r"폴리에스[터테]르?|polyester",
    Material.NYLON: r"나일론|nylon",
    Material.FLEECE: r"플리스|후리스|fleece",
}
FITS = {
    Fit.SLIM: r"슬림",
    Fit.REGULAR: r"레귤러|스탠다드",
    Fit.OVERSIZED: r"오버\s*사이즈|오버\s*핏",
}


@dataclass
class SavedPage:
    """페이지에 적힌 그대로의 값. 정리한 값은 materials()처럼 따로 뽑는다."""

    source: str
    url: str
    number: str
    name: str
    price: int | None
    list_price: int | None
    brand: str | None
    description: str | None
    photo: str
    extra_photos: list[str]  # 대표 사진 말고 상품 사진 칸에 있던 것
    detail_photos: list[str]  # 상세 설명 안의 사진. 페이지 순서 그대로
    hashtags: list[str]
    facts: dict[str, str]  # 표와 목록에 "이름: 값"으로 적힌 것(성별, 소재, 색상 등)
    sizes: dict[str, dict[str, float]]  # 사이즈 → 부위 → cm. 페이지의 이름 그대로
    files: dict[str, bytes] = field(repr=False, default_factory=dict)

    def fact(self, *names: str) -> str | None:
        """이름이 names로 끝나는 첫 값. "제품 소재"도 "소재"로 찾는다."""
        for name in names:
            for key, value in self.facts.items():
                if key.replace(" ", "").endswith(name):
                    return value
        return None

    def materials(self) -> tuple[Material, ...]:
        text = self.fact("소재") or ""
        # 안감과 충전재는 겉감이 아니다
        text = re.split(r"안감|충전재|배색", text)[0].lower()
        return tuple(m for m, rule in MATERIALS.items() if re.search(rule, text))

    def fit(self) -> Fit | None:
        found = [
            f for f, rule in FITS.items() if re.search(rule, self.fact("핏") or "")
        ]
        return found[0] if len(found) == 1 else None

    def gender(self) -> str | None:
        """페이지에 적힌 성별. 적혀 있지 않으면 사진으로 짐작하지 않는다."""
        text = self.fact("성별") or ""
        men, women = "남" in text, "여" in text
        if "공용" in text or (men and women):
            return "unisex"
        return "male" if men else "female" if women else None

    def measurements(self) -> dict[str, Measurements]:
        return {
            size: Measurements(
                **{MEASURES[k]: v for k, v in parts.items() if k in MEASURES}
            )
            for size, parts in self.sizes.items()
        }

    def file(self, url: str) -> bytes | None:
        """주소의 사진. 같은 사진이 크기만 달리 저장됐으면(?w=78) 가장 큰 파일이다."""
        same = [data for key, data in self.files.items() if bare(key) == bare(url)]
        return self.files.get(url) or max(same, key=len, default=None)


class Dom(HTMLParser):
    """필요한 것만 모은다: meta, 글, 사진, 표, 목록."""

    def __init__(self, base: str) -> None:
        super().__init__()
        self.base = base
        self.meta: dict[str, str] = {}
        self.text: list[str] = []
        self.images: list[tuple[str, str, bool]] = []  # (주소, alt, 상세 설명 안인지)
        self.tables: list[list[list[tuple[str, str]]]] = []
        self.pairs: list[tuple[str, str]] = []
        self.stack: list[tuple[str, bool]] = []
        self.cell: list[str] | None = None
        self.term = ""
        self.skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        fields = {key: value or "" for key, value in attrs}
        inside = bool(self.stack) and self.stack[-1][1]
        inside |= "goods-content-html" in fields.get("class", "").split()
        if tag in BLOCK:
            self.text.append("\n")
        if tag == "meta":
            key = fields.get("property") or fields.get("name")
            if key:
                self.meta.setdefault(key, fields.get("content", "").strip())
        elif tag == "img":
            src = fields.get("data-src") or fields.get("src")
            url = urljoin(self.base, src) if src else ""
            if urlsplit(url).scheme == "https" and urlsplit(url).hostname:
                self.images.append((url, fields.get("alt", ""), inside))
        elif tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self.tables[-1].append([])
        elif tag in ("td", "th", "dt", "dd"):
            self.cell = []
        if tag in ("script", "style"):
            self.skip += 1
        if tag not in VOID:
            self.stack.append((tag, inside))

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        if tag in ("td", "th", "dt", "dd") and self.cell is not None:
            value = " ".join("".join(self.cell).split())
            if tag in ("td", "th") and self.tables and self.tables[-1]:
                self.tables[-1][-1].append((tag, value))
            elif tag == "dt":
                self.term = value
            elif tag == "dd" and self.term:
                self.pairs.append((self.term, value))
                self.term = ""
            self.cell = None
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break
        if tag in BLOCK:
            self.text.append("\n")

    def handle_data(self, data: str) -> None:
        if self.skip:
            return
        self.text.append(data)
        if self.cell is not None:
            self.cell.append(data)

    def lines(self) -> list[str]:
        rows = "".join(self.text).split("\n")
        return [line for row in rows if (line := " ".join(row.split()))]


def read(raw: bytes) -> SavedPage:
    """저장한 파일 하나를 읽는다. 상품 페이지가 아니면 ValueError."""
    message = message_from_bytes(raw, policy=policy.default)
    address = str(message.get("Snapshot-Content-Location", "")).strip()
    if not address or not message.is_multipart():
        raise ValueError("Chrome의 '웹페이지, 단일 파일(.mhtml)' 저장 파일이 아닙니다")
    source, original = canonical(address.partition("?")[0].partition("#")[0])
    html, files = "", {}
    for part in message.walk():
        where = str(part.get("Content-Location", "")).strip()
        body = part.get_payload(decode=True)
        if not isinstance(body, bytes):
            continue
        if part.get_content_type() == "text/html" and not html:
            html = body.decode("utf-8", "replace")
        elif part.get_content_maintype() == "image" and where:
            files[where] = body
    dom = Dom(address)
    dom.feed(html)
    dom.close()
    match = re.search(r"\d+", urlsplit(original).path)
    number = match[0] if match else ""
    title = dom.meta.get("og:title", "").removesuffix(" - 에이블리").strip()
    lines = dom.lines()
    if source == "musinsa":
        details = [url for url, alt, _ in dom.images if alt.startswith("content-img-")]
    else:
        details = [url for url, _, inside in dom.images if inside]
    # 분류는 부르는 쪽이 정한다. 여기서는 이름·가격 읽는 규칙만 함께 쓴다
    item = product(
        original,
        Category.TOP,
        dom.meta | {"og:title": title},
        "\n".join(lines),
        details,
    )
    photo = item.image_url or ""
    normal = won(dom.meta.get("product:price:normal_price", ""))
    seen = {bare(url) for url in [photo, *details]}
    extra: list[str] = []
    for url, _, inside in dom.images:
        # 추천 상품 사진이 섞이지 않게 주소에 이 상품 번호가 있는 것만 받는다
        if not inside and bare(url) not in seen and number in re.split(r"[/_.]", url):
            seen.add(bare(url))
            extra.append(url)
    return SavedPage(
        source=source,
        url=original,
        number=number,
        name=item.name,
        price=item.price,
        list_price=normal if normal and item.price and normal > item.price else None,
        brand=dom.meta.get("product:brand") or None,
        description=dom.meta.get("og:description") or None,
        photo=photo,
        extra_photos=extra,
        detail_photos=list(item.detail_image_urls),
        hashtags=list(
            dict.fromkeys(x for x in lines if re.fullmatch(r"#[^\s#]{1,30}", x))
        ),
        facts=dict(facts(dom)),
        sizes=sizes(dom),
        files=files,
    )


def bare(url: str) -> str:
    return url.partition("?")[0]


def facts(dom: Dom) -> Iterator[tuple[str, str]]:
    seen = set()
    pairs = list(dom.pairs)
    for table in dom.tables:
        for row in table:
            for (kind, name), (other, value) in pairwise(row):
                if kind == "th" and other == "td":
                    pairs.append((name, value))
    for name, value in pairs:
        if name and value and name not in seen:
            seen.add(name)
            yield name, value


def sizes(dom: Dom) -> dict[str, dict[str, float]]:
    """실측표. 부위가 윗줄에 있는 표와 왼쪽 칸에 있는 표를 모두 읽는다."""
    for table in dom.tables:
        grid = [[value for _, value in row] for row in table if row]
        for rows in (grid, [list(row) for row in zip(*grid, strict=False)]):
            if not rows or sum(clean(x) in MEASURES for x in rows[0]) < 2:
                continue
            found: dict[str, dict[str, float]] = {}
            for row in rows[1:]:
                parts = {}
                for name, value in zip(rows[0][1:], row[1:], strict=False):
                    if match := re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:cm)?", value):
                        parts[clean(name)] = float(match[1])
                if row[0] and parts:
                    found[row[0]] = parts
            if found:
                return found
    return {}


def clean(name: str) -> str:
    return re.sub(r"\(.*?\)|\s", "", name)


def to_product(page: SavedPage, category: Category) -> Product:
    """등록할 상품. 해시태그·실측은 상품 표에 칸이 없어 넣지 않는다."""
    item = product(
        page.url,
        category,
        {"og:title": page.name, "og:image": page.photo},
        "",
        [*page.extra_photos, *page.detail_photos],
    )
    item.price, item.list_price = page.price, page.list_price
    item.brand, item.description = page.brand, page.description or ""
    item.gender = Gender(page.gender() or Gender.UNKNOWN)
    item.attributes = item.attributes.model_copy(
        update={"materials": page.materials(), "fit": page.fit()}
    )
    return item
