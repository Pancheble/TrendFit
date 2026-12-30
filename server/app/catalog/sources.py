"""실제 상품의 공급처. 이용 조건과, 받은 파일을 우리 형식으로 바꾸는 법이 함께 있다.

조건을 확인한 곳만 여기에 더한다(docs/tech/data-sources.md). 파일은 믿지 않는 데이터다.
"""

import csv
import gzip
import json
import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterator
from html import unescape
from pathlib import Path
from typing import Any, NamedTuple

from app.catalog.models import AboItem, ItemData, ObfItem, RiseItem
from app.catalog.photos import OBF_BUCKET
from app.contract import Category, ColorName, Material

# 공급처 이름. DB와 폴더 이름에도 쓴다
ABO, OBF = "amazon_berkeley_objects", "open_beauty_facts"
RISE = "rise_second_hand_fashion"

MAX_LINE = 20 * 1024 * 1024  # 상품 하나가 이보다 길면 압축 폭탄이나 깨진 파일이다


class Found(NamedTuple):
    source_id: str
    source_url: str
    data: ItemData | None
    dropped: str | None  # 등록하지 않는 이유


class Source(NamedTuple):
    label: str
    license: str
    license_url: str
    home_url: str
    changes: str  # 우리가 고친 것. 두 라이선스 모두 밝히라고 한다
    table: type[AboItem] | type[ObfItem] | type[RiseItem]
    read: Callable[[Path], Iterator[Found]]


def lines(path: Path) -> Iterator[dict[str, Any]]:
    """한 줄이 상품 하나인 JSON. 파일을 디스크에 풀지 않고 읽는다."""
    with gzip.open(path, "rb") as file:
        while line := file.readline(MAX_LINE + 1):
            if len(line) > MAX_LINE:
                raise ValueError(f"{path.name}: 한 줄이 너무 길다")
            yield json.loads(line)


def tidy(text: object, limit: int = 200) -> str:
    """태그와 제어 문자를 빼고 빈칸을 정리한다."""
    plain = re.sub(r"<[^<>]*>", " ", unescape(str(text or "")))
    plain = "".join(c if c.isprintable() else " " for c in plain)
    return " ".join(plain.split())[:limit].strip()


def fold(text: str) -> str:
    """대소문자와 악센트를 없앤다. 견줄 때만 쓴다."""
    parts = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in parts if not unicodedata.combining(c))


# --- Amazon Berkeley Objects

ABO_CATEGORIES = {
    "SHOES": Category.SHOES,
    "BOOT": Category.SHOES,
    "SANDAL": Category.SHOES,
    "TECHNICAL_SPORT_SHOE": Category.SHOES,
    "HANDBAG": Category.BAG,
    "BACKPACK": Category.BAG,
    "WALLET": Category.BAG,
    "TOTE_BAG": Category.BAG,
    "BAG": Category.BAG,
    "HAT": Category.HAT,
}
# 모자로 분류돼 있지만 얼굴과 목을 가리는 천이다
NOT_HAT = re.compile(r"gaiter|balaclava|bandana|scarf|scarves|face ?(mask|cover)|sock")
# 이름 끝의 사이즈. 사이즈만 다른 줄을 한 상품으로 묶으니 이름에서도 뺀다
SIZE = re.compile(
    r"[\s,(-]+(?:(?:us|uk|eu)[\s-]*)?\d{1,2}(?:\.\d)?(?:\s*[/-]\s*\d{1,2}(?:\.\d)?)?"
    r"\s*(?:[bdmwn]|wide|narrow|2e|4e)?\s*\(?"
    r"(?:us|uk|eu|big kid|little kid|toddler|infant)\b.*$"
    r"|[\s,(-]+(?:us|uk|eu)[\s-]*\d{1,2}(?:\.\d)?\)?$"
    r"|,\s*(?:(?:wo)?mens? )?\d{1,2}(?:\.\d)?$",
    re.IGNORECASE,
)
C, M = ColorName, Material
# 공급처가 적어 둔 색 이름. 여러 나라 말이 섞여 있다
COLORS = {
    C.BLACK: "black negro nero noir schwarz zwart",
    C.WHITE: "white blanco bianco blanc weiss wit ivory",
    C.GRAY: "grey gray gris grigio grau grijs charcoal",
    C.BEIGE: "beige nude cream",
    C.BROWN: "brown marron marrone braun bruin tan cognac chestnut camel taupe",
    C.KHAKI: "khaki olive",
    C.NAVY: "navy marino marineblauw",
    C.BLUE: "blue azul blu bleu blau blauw",
    C.GREEN: "green verde vert grun groen",
    C.YELLOW: "yellow amarillo giallo jaune gelb geel",
    C.ORANGE: "orange naranja arancione oranje",
    C.RED: "red rojo rosso rouge rot rood burgundy",
    C.PINK: "pink rosa rose roze",
    C.PURPLE: "purple morado viola violet lila paars",
}
COLOR_OF = {word: name for name, words in COLORS.items() for word in words.split()}
MATERIALS = (
    (M.FAUX_LEATHER, r"(faux|synthetic|vegan|pu) leather|^pu$|polyurethane"),
    (M.LEATHER, r"leather|suede|nubuck|^(cuir|cuero|pelle|leder|daim|gamuza)$"),
    (M.COTTON, r"cotton|^(coton|algodon|baumwolle)$"),
    (M.WOOL, r"\bwool"),
    (M.DENIM, r"denim"),
    (M.LINEN, r"\blinen"),
    (M.POLYESTER, r"polyester|poliester"),
    (M.NYLON, r"nylon"),
    (M.FLEECE, r"fleece"),
)


def color_of(texts: list[str]) -> ColorName | None:
    """적힌 색이 하나일 때만 쓴다. 남색과 카키는 파랑, 초록과 함께 적힌 것이 많다."""
    words = {w for text in texts for w in re.findall(r"[a-z]+", fold(text))}
    found = {COLOR_OF[w] for w in words if w in COLOR_OF}
    if C.NAVY in found:
        found.discard(C.BLUE)
    if C.KHAKI in found:
        found.discard(C.GREEN)
    return found.pop() if len(found) == 1 else None


def materials_of(texts: list[str]) -> tuple[Material, ...]:
    found = []
    for text in map(fold, texts):
        for material, pattern in MATERIALS:
            text, count = re.subn(pattern, " ", text)
            if count:
                found.append(material)
    return tuple(dict.fromkeys(found))


def texts(row: dict[str, Any], key: str) -> list[str]:
    """여러 말로 적힌 값. 영어를 앞에 둔다."""
    values = [v for v in row.get(key) or [] if v.get("value")]
    values.sort(key=lambda v: not str(v.get("language_tag", "en")).startswith("en"))
    return [str(v["value"]) for v in values]


def read_abo(folder: Path) -> Iterator[Found]:
    files = sorted(folder.glob("listings_*.json.gz"))
    if len(files) != 16:
        raise FileNotFoundError(f"상품 목록 16개가 있어야 한다. 지금 {len(files)}개다")
    with gzip.open(folder / "images.csv.gz", "rt", encoding="utf-8") as file:
        paths = {row["image_id"]: row["path"] for row in csv.DictReader(file)}
    for path in files:
        for row in lines(path):
            category = ABO_CATEGORIES.get(row["product_type"][0]["value"])
            if category:
                yield abo_item(row, category, paths.get(row.get("main_image_id", "")))


def abo_item(row: dict[str, Any], category: Category, path: str | None) -> Found:
    item_id, domain = str(row["item_id"]), str(row["domain_name"])
    if not re.fullmatch(r"\w+", item_id) or not re.fullmatch(r"[a-z.]+", domain):
        raise ValueError(f"상품 번호가 이상하다: {item_id[:50]}")
    source_id = f"{item_id}@{domain}"
    # 데이터 설명서가 알려 준 주소다. 지금은 없는 페이지일 수 있다
    url = f"https://www.{domain}/dp/{item_id}"
    raw = tidy(next(iter(texts(row, "item_name")), ""))
    name = SIZE.sub("", raw) or raw
    if name.endswith(")") and "(" not in name:
        name = name.rstrip(") ")
    if not name:
        return Found(source_id, url, None, "이름 없음")
    nodes = " ".join(str(n.get("node_name")) for n in row.get("node") or [])
    if category is Category.HAT and NOT_HAT.search(fold(f"{raw} {nodes}")):
        return Found(source_id, url, None, "모자가 아님")
    if path and not re.fullmatch(r"[0-9a-f]{2}/[0-9a-f]{8}\.(jpg|png)", path):
        raise ValueError(f"사진 경로가 이상하다: {path[:50]}")
    standard = [
        str(value)
        for color in row.get("color") or []
        for value in color.get("standardized_values") or []
    ]
    brand = tidy(next(iter(texts(row, "brand")), ""), 80)
    color = color_of([*texts(row, "color"), *standard])
    if color in (None, C.BLUE, C.GREEN):  # 이름에만 더 자세히 적힌 것이 있다
        # 브랜드 이름의 색(RED WAGON)은 상품의 색이 아니다
        unbranded = re.sub(re.escape(fold(brand)), " ", fold(raw)) if brand else raw
        color = color_of([unbranded]) or color
    data = ItemData(
        name=name,
        brand=brand or None,
        description=tidy(" ".join(texts(row, "bullet_point")[:3]), 600),
        category=category,
        color=color,
        materials=materials_of(
            texts(row, "material")[:1] or texts(row, "fabric_type")[:1]
        ),
        model=tidy(next(iter(texts(row, "model_number")), ""), 80) or None,
        photo=f"{ABO}/{path[3:11]}.jpg" if path else None,
        photo_url=path and f"{ABO_URL}/images/small/{path}",
    )
    return Found(source_id, url, data, None)


ABO_URL = "https://amazon-berkeley-objects.s3.amazonaws.com"


# --- Open Beauty Facts

# 브랜드 칸에 함께 적힌 회사 이름
COMPANIES = {
    "unilever",
    "henkel",
    "beiersdorf",
    "procter & gamble",
    "colgate-palmolive",
    "johnson & johnson",
    "l'oreal norge as",
    "l'oreal consumer products",
    "pierre fabre",
}
# 우리 카테고리에 없는 제품. 하나라도 걸리면 등록하지 않는다
OTHER = re.compile(
    r"tooth|dentif|zahn|tandpasta|mouth ?wash|bain de bouche|mundsp|floss"
    r"|deo\b|deodor|desodor|antitransp|anti-?perspir"
    r"|shower|douche|dusch|ducha|doccia|bath|\bbain|bade|\bbano\b|\bbagno|bubble"
    r"|soap|savon|seife|jabon|sapone|zeep|sabonete|(body|hand) ?wash|lavant"
    r"|intimate|intim|shav|rasage|raser|rasier|afeit|razor|barba|beard|\bbart"
    r"|nail|ongle|nagel(?!creme)|unas\b|unghie|unhas|vernis|smalto"
    r"|parfum\b|perfume|eau de|cologne"
    r"|mascara\b(?! facial)|eyeliner|kajal|\beye ?(shadow|brow|pencil|lash)|brow\b"
    r"|foundation|fond de teint|concealer|blush|powder|poudre|puder|bronz|contour"
    r"|highlighter|primer|palette|talc|tattoo"
    r"|wipes|lingette|tucher|toallita|salviett|cotton|coton\b|pads?\b|tampon|diaper"
    r"|hair ?(color|colour|dye|spray|gel|wax|removal)|haar(spray|gel|farbe|wachs)"
    r"|coloration|laque\b|coiffant|styling|depil|epil|enthaar|wax\b"
    r"|supplement|capsule|tablet|vitamins\b|detergent|lessive|candle|condom|lubric"
    r"|bottle|insect|repel|sanitizer|desinf|hydro-?alcool|alcohol"
)
NAMES = {
    Category.LIP: re.compile(
        r"\blip(s|sticks?|gloss|balm|liner|care|pen)?\b|\blippen|\blevres?\b"
        r"|\blabios\b|\blabial(es)?\b|\blabbra\b|\bburrocacao|\bdudak\b"
        r"|\brossetto|\bbatom\b"
    ),
    Category.HAIRCARE: re.compile(
        r"shampoo|shampoing|\bchamp[uo]\b|szampon|sampuan|\bsampon|шампун|شامبو"
        r"|conditioner|condicionador|acondicionador|spulung|cremespoeling"
        r"|apres[- ]shamp|leave[- ]?in\b|capillaire"
        r"|haar(kur|maske|ol|serum|milch)"
        r"|\bhair[ -]?(mask|oil|serum|cream|milk|treatment|tonic|lotion|butter)"
        r"|(masque|soin|huile|serum|creme|lait|baume)s? (pour )?(les )?cheveux"
        r"|(mascarilla|aceite|crema|serum) (capilar|para el cabello|cabello)"
        r"|(maschera|olio|balsamo|crema) (per )?(i )?capelli"
    ),
    Category.SKINCARE: re.compile(
        # 부위 + 제형
        r"\b(face|facial|body|hand|foot|night|day|skin|eye|visage|corps|mains?|pieds"
        r"|gesichts?|korper|fuss|nacht|tages|augen|viso|corpo|mani|cara|rostro"
        r"|corporal|manos)[\w' ,&+-]{0,25}(cream|lotion|milk|butter|oil|serum|mask"
        r"|creme|lait|huile|masque|gel|maske|milch|crema|loc?ion|leche|aceite|olio"
        r"|latte|cleanser|scrub|toner|wash|moisturi[sz]er|balm)"
        # 제형 + 부위
        r"|(creme|lait|huile|serum|masque|gel|baume|crema|leche|locion|aceite"
        r"|mascarilla|latte|olio|maschera|gommage|eau|soin)s? ([\w'-]+ ){0,3}"
        r"(visage|corps|mains?|pieds|viso|corpo|mani|cara|facial|corporal|manos"
        r"|rostro|yeux|nuit|jour|notte|giorno|noche|dia)\b"
        r"|(body|gesichts|hand|fuss|nacht|tages|korper|sonnen)"
        r"(lotion|creme|milch|butter|spray|milk|maske|serum|gel|wasser|ol)\b"
        # 자외선 차단
        r"|sunscreen|sun ?(cream|milk|lotion|spray|gel)|after ?sun|apres[- ]soleil"
        r"|(creme|lait|spray|huile) solaire|(protector|crema) solar|sonnenschutz"
        r"|zonnebrand|\b(spf|lsf|fps) ?\d"
        # 그 밖에 이름만으로 알 수 있는 것
        r"|moisturi[sz]er|moisturi[sz]ing (cream|lotion)|hydrating (cream|lotion)"
        r"|creme hydratante|crema (hidratante|idratante)|feuchtigkeitscreme"
        r"|micell|mizellen|\btoner\b|\bcleanser|demaquill|\bserum\b|cold cream"
        r"|\bpeel(ing)?\b|gommage|huidcreme|\blotion\b"
        r"|anti[- ]?(age|aging|wrinkle|rides?)\b"
    ),
}
# 이름에 종류가 없을 때 쓰는 Open Beauty Facts의 분류
TAGS = {
    Category.LIP: "lip-balms lip-makeup lipsticks lip-cosmetics lip-glosses "
    "lip-make-up",
    Category.HAIRCARE: "shampoos shampoo hair-conditioners hair-conditioner "
    "hair-masks hair-oils",
    Category.SKINCARE: "facial-creams body-creams hand-creams body-milks suncare "
    "sunscreen cleansers face-masks body-oils day-creams night-creams "
    "anti-aging-face-care-products cleansing-waters micellar-water face-lotions "
    "face-serums moisturizers moisturizer body-lotion body-lotions body-scrubs "
    "face-scrubs facial-sunscreens foot-creams",
}
TAGGED = {c: {f"en:{tag}" for tag in tags.split()} for c, tags in TAGS.items()}


def cosmetic(name: str, tags: list[str]) -> Category | str:
    """이름을 먼저 보고, 없으면 분류를 본다. 정할 수 없으면 뺄 이유를 돌려준다."""
    name = fold(name)
    if OTHER.search(name):
        return "우리 카테고리에 없는 제품"
    named = {c for c, pattern in NAMES.items() if pattern.search(name)}
    if Category.LIP in named:  # 'SPF 15 립밤'도 립이다
        named = {Category.LIP}
    elif Category.HAIRCARE in named:  # '헤어 세럼'도 헤어케어다
        named = {Category.HAIRCARE}
    known = {t.lower().replace(" ", "-") for t in tags}
    tagged = {c for c, wanted in TAGGED.items() if known & wanted}
    if named and tagged and not named & tagged:
        return "이름과 분류가 다름"
    found = named or tagged
    if len(found) > 1:
        return "분류가 여럿"
    return found.pop() if found else "분류를 알 수 없음"


def front_photo(row: dict[str, Any]) -> str | None:
    """앞면으로 고른 사진의 번호. 덤프에 옛 형식과 새 형식이 섞여 있다."""
    images = row.get("images") or {}
    fronts = dict((images.get("selected") or {}).get("front") or {})
    fronts |= {k[6:]: v for k, v in images.items() if k.startswith("front_")}
    front = fronts.get(row.get("lang")) or next(iter(fronts.values()), None)
    number = str((front or {}).get("imgid") or "")
    return number if re.fullmatch(r"\d{1,4}", number) else None


def read_obf(folder: Path) -> Iterator[Found]:
    found = []
    for row in lines(folder / "openbeautyfacts-products.jsonl.gz"):
        # 전성분이 적힌 것만 원본으로 센다(docs/tech/data-pipeline.md)
        if str(row.get("ingredients_text") or "").strip():
            found.append(obf_item(row))
    # 'nivea'와 'Nivea'를 가장 많이 쓴 표기로 맞춘다
    spelled = Counter(f.data.brand for f in found if f.data and f.data.brand)
    best: dict[str, str] = {}
    for brand, _ in spelled.most_common():
        best.setdefault(fold(brand), brand)
    for item in found:
        if item.data and item.data.brand:
            brand = best[fold(item.data.brand)]
            item = item._replace(data=item.data.model_copy(update={"brand": brand}))
        yield item


def obf_item(row: dict[str, Any]) -> Found:
    code = str(row.get("code") or "")
    url = f"https://world.openbeautyfacts.org/product/{code}"
    if not re.fullmatch(r"\d{8,14}", code):
        return Found(code[:50], url[:200], None, "바코드가 이상함")
    keys = ("product_name", "product_name_en", "generic_name", "generic_name_en")
    names = [tidy(row.get(key)) for key in keys]
    name = names[0] or names[1] or names[2]
    if not name:
        return Found(code, url, None, "이름 없음")
    category = cosmetic(" ".join(names), row.get("categories_tags") or [])
    if not isinstance(category, Category):
        return Found(code, url, None, category)
    brands = [tidy(b, 80) for b in str(row.get("brands") or "").split(",")]
    brands = [b for b in brands if b]
    brand = next((b for b in brands if fold(b) not in COMPANIES), None)
    quantity = tidy(row.get("quantity"), 40) or None
    kind = names[2] or names[3]
    number = front_photo(row)
    full = code.zfill(13)
    return Found(
        code,
        url,
        ItemData(
            name=name,
            brand=brand or next(iter(brands), None),
            description=" · ".join(x for x in (kind, quantity) if x and x != name),
            category=category,
            quantity=quantity,
            ingredients=str(row["ingredients_text"]).replace("\0", "").strip(),
            photo=number and f"{OBF}/{code}-{number}.jpg",
            photo_url=number
            and f"{OBF_BUCKET}{full[:3]}/{full[3:6]}/{full[6:9]}/{full[9:]}"
            f"/{number}.400.jpg",
        ),
        None,
    )


# --- Clothing Dataset for Second-Hand Fashion (RISE, Wargön Innovation, Myrorna)

RISE_URL = "https://zenodo.org/records/13788681"


def read_rise(folder: Path) -> Iterator[Found]:
    """고르고 정리한 목록(items.jsonl.gz)을 읽는다. 사진은 이미 photos/에 있다.

    원본은 26.8GB zip 하나라 여기서 받지 않는다. 가격은 스웨덴 중고 가격대라
    넣지 않는다.
    """
    for row in lines(folder / "items.jsonl.gz"):
        number = str(row["source_id"])
        if not re.fullmatch(r"\d{4}(_\d\d){5}", number):
            raise ValueError(f"상품 번호가 이상하다: {number[:50]}")
        files = [str(name) for name in row["photos"]]
        if not files or any(
            not re.fullmatch(rf"{number}-[a-z]+\.jpg", f) for f in files
        ):
            raise ValueError(f"사진 이름이 이상하다: {number}")
        name = tidy(row["name"])
        if not name:
            yield Found(number, RISE_URL, None, "이름 없음")
            continue
        data = ItemData(
            name=name,
            brand=tidy(row.get("brand"), 80) or None,
            description=tidy(row.get("description"), 600),
            category=row["category"],
            color=row.get("color"),
            materials=row.get("materials") or (),
            fit=row.get("fit"),
            pattern=row.get("pattern"),
            photo=f"{RISE}/{files[0]}",
            photo_url=RISE_URL,  # 파일이 없으면 받는 대신 실패로 남는다
            detail_photos=tuple(f"{RISE}/{f}" for f in files[1:]),
        )
        yield Found(number, RISE_URL, data, None)


SOURCES = {
    ABO: Source(
        "Amazon.com (Amazon Berkeley Objects)",
        "CC BY 4.0",
        "https://creativecommons.org/licenses/by/4.0/",
        "https://amazon-berkeley-objects.s3.amazonaws.com/index.html",
        "이름 끝의 사이즈를 빼고, 분류·색·소재를 우리 이름으로 바꾸고, "
        "사이즈만 다른 줄을 묶고, 사진을 다시 압축했어요.",
        AboItem,
        read_abo,
    ),
    OBF: Source(
        "Open Beauty Facts",
        "ODbL 1.0",
        "https://opendatacommons.org/licenses/odbl/1-0/",
        "https://world.openbeautyfacts.org/",
        "분류를 우리 이름으로 바꾸고, 브랜드 표기를 맞추고, 같은 상품을 묶고, "
        "사진을 다시 압축했어요. 사진은 CC BY-SA예요.",
        ObfItem,
        read_obf,
    ),
    RISE: Source(
        "Clothing Dataset for Second-Hand Fashion (RISE, Wargön Innovation, Myrorna)",
        "CC BY 4.0",
        "https://creativecommons.org/licenses/by/4.0/",
        RISE_URL,
        "중고 옷이에요. 사진을 바로 세우고 배경을 지우고 다시 압축했어요. "
        "상품명은 원본의 종류와 브랜드로 만들었어요.",
        RiseItem,
        read_rise,
    ),
}
