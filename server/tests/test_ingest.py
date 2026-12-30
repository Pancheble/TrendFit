"""실제 상품 가져오기. 작은 견본 파일로 돌리고 API와 명령으로 본다. 네트워크는 없다."""

import csv
import gzip
import json
from collections.abc import Iterator
from io import BytesIO, StringIO
from pathlib import Path
from typing import Any
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from test_products import names, product

from app.catalog import ingest, photos, tagger
from app.catalog.models import (
    AboItem,
    DuplicateReview,
    ObfItem,
    Product,
    TagReview,
    TagSource,
)
from app.catalog.photos import file_of
from app.catalog.review import fix
from app.catalog.sources import ABO, OBF, RISE
from app.catalog.tagger import Meter, Reading, Source
from app.contract import ProductKind
from app.cosmetics.models import IngredientList, ProductIngredient

Row = dict[str, Any]


def photo(color: str, shape: int = 0) -> bytes:
    image = Image.new("RGB", (120, 120), "white")
    draw = ImageDraw.Draw(image)
    if shape:
        draw.ellipse((10, 10, 60, 110), fill=color)
    else:
        draw.rectangle((20, 50, 110, 100), fill=color)
    out = BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


# 견본 사진. 3번은 1번과 거의 같다
WEB = {
    "aa/aa000001.jpg": photo("#7a5238"),
    "aa/aa000002.jpg": photo("#202022", 1),
    "aa/aa000003.jpg": photo("#7c5439"),
}


def shoe(item_id: str, name: str, image: int | None = 1, **values: Any) -> Row:
    def text(value: str) -> list[Row]:
        return [{"language_tag": "en_US", "value": value}]

    row: Row = {
        "item_id": item_id,
        "domain_name": "amazon.com",
        "product_type": [{"value": "SHOES"}],
        "item_name": text(name) if name else [],
        "brand": text("Walker"),
        "color": text("Brown"),
        "model_number": [{"value": "W1"}],
    }
    if image:
        row["main_image_id"] = f"img{image}"
    return row | values


def cosmetic(code: str, name: str, **values: Any) -> Row:
    return {
        "code": code,
        "lang": "en",
        "product_name": name,
        "brands": "Unilever, Dove",
        "quantity": "50 ml",
        "ingredients_text": "Aqua, Glycerin",
    } | values


class Shop:
    """받은 파일을 견본으로 바꾸고 돌린다."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.fetched: list[str] = []
        self.on_server: dict[str, tuple[int, bytes]] = {}

    def abo(self, *rows: Row) -> None:
        folder = self.folder / ABO
        folder.mkdir(exist_ok=True)
        for number in range(16):
            part = rows if number == 0 else ()
            self.write(folder / f"listings_{number:x}.json.gz", part)
        text = StringIO()
        table = csv.writer(text)
        table.writerow(["image_id", "height", "width", "path"])
        table.writerows([f"img{p[-5]}", 120, 120, p] for p in WEB)
        (folder / "images.csv.gz").write_bytes(gzip.compress(text.getvalue().encode()))
        ingest.run(ABO)

    def obf(self, *rows: Row) -> None:
        (self.folder / OBF).mkdir(exist_ok=True)
        self.write(self.folder / OBF / "openbeautyfacts-products.jsonl.gz", rows)
        ingest.run(OBF)

    @staticmethod
    def write(path: Path, rows: Any) -> None:
        lines = "".join(json.dumps(row) + "\n" for row in rows)
        path.write_bytes(gzip.compress(lines.encode()))


class ObfServer:
    """Open Beauty Facts 사진 서버 흉내."""

    def __init__(self, shop: Shop) -> None:
        self.shop = shop

    def request(self, method: str, path: str, headers: dict[str, str]) -> None:
        self.answer = self.shop.on_server.get(path, (404, b""))
        self.status = self.answer[0]

    def getresponse(self) -> "ObfServer":
        return self

    def read(self, size: int) -> bytes:
        return self.answer[1][:size]

    def close(self) -> None:
        pass


@pytest.fixture
def shop(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Shop]:
    shop = Shop(tmp_path)

    def fetch(url: str) -> bytes:
        shop.fetched.append(url)
        for path, data in WEB.items():
            if url.endswith(path):
                return data
        raise HTTPError(url, 404, "Not Found", None, None)  # type: ignore[arg-type]

    monkeypatch.setattr(photos, "DATA", tmp_path)
    monkeypatch.setattr(photos, "PHOTOS", tmp_path / "photos")
    monkeypatch.setattr(photos, "fetch", fetch)
    monkeypatch.setattr(photos, "obf_server", ObfServer(shop))
    yield shop


def items(client: TestClient, **params: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = client.get("/api/products", params=params).json()[
        "items"
    ]
    return found


def test_수집부터_목록까지_이어서_돈다(client: TestClient, shop: Shop) -> None:
    shop.abo(
        shoe("A1", "Walker Loafer, Brown, 9 B US"),
        shoe("A2", "Walker Loafer, Brown, 10 B US"),  # 사이즈만 다르다
        shoe("A1", "Walker Loafer, Brown", domain_name="amazon.ca"),
        shoe("A3", "Walker Boot", 2, color=[], product_type=[{"value": "BOOT"}]),
        shoe("A4", "Sun Hat", None, product_type=[{"value": "HAT"}]),
        shoe("A5", "Neck Gaiter", None, product_type=[{"value": "HAT"}]),
        shoe("A6", ""),
        shoe("A7", "Phone Case", product_type=[{"value": "CELLULAR_PHONE_CASE"}]),
    )

    found = {i["name"]: i for i in items(client)}
    assert set(found) == {"Walker Loafer, Brown", "Walker Boot", "Sun Hat"}
    loafer = found["Walker Loafer, Brown"]
    assert (loafer["kind"], loafer["price"], loafer["stock"]) == ("real", None, 0)
    assert loafer["attributes"]["color"]["name"] == "brown"
    assert file_of(loafer["image_url"]).is_file()
    assert found["Sun Hat"]["attributes"]["category"] == "hat"
    assert found["Sun Hat"]["image_url"] is None
    source = client.get(f"/api/products/{loafer['id']}").json()["source"]
    assert source["license"] == "CC BY 4.0"
    assert source["url"].startswith("https://www.amazon.c")


def test_중고_옷은_앞뒤_사진과_라벨_속성까지_등록된다(
    client: TestClient, shop: Shop
) -> None:
    folder = shop.folder / "photos" / RISE
    folder.mkdir(parents=True)
    coat: Row = {
        "source_id": "2024_03_19_09_38_14",
        "name": "Dorian Eng 코트",
        "category": "outer",
        "color": "brown",
        "materials": ["wool"],
        "fit": "regular",
        "photos": ["2024_03_19_09_38_14-front.jpg", "2024_03_19_09_38_14-back.jpg"],
    }
    lost = coat | {
        "source_id": "2024_03_19_09_38_15",
        "name": "사진 없는 코트",
        "photos": ["2024_03_19_09_38_15-front.jpg"],
    }
    for name in coat["photos"]:
        (folder / name).write_bytes(photo("#7a5238"))
    (shop.folder / RISE).mkdir()
    shop.write(shop.folder / RISE / "items.jsonl.gz", [coat, lost])
    ingest.run(RISE)

    found = {i["name"]: i for i in items(client)}
    assert found["사진 없는 코트"]["image_url"] is None
    item = found["Dorian Eng 코트"]
    assert (item["kind"], item["price"]) == ("real", None)
    assert item["attributes"]["fit"] == "regular"
    assert item["attributes"]["materials"] == ["wool"]
    detail = client.get(f"/api/products/{item['id']}").json()
    assert file_of(item["image_url"]).is_file()
    assert [file_of(url).name for url in detail["detail_image_urls"]] == [
        "2024_03_19_09_38_14-back.jpg"
    ]
    assert detail["source"]["license"] == "CC BY 4.0"


def test_출처별로_단계마다_수가_나온다(session: Session, shop: Shop) -> None:
    session.add(product(name="셔츠", kind=ProductKind.VIRTUAL_SELLER))
    session.commit()
    shop.abo(shoe("A1", "Loafer"), shoe("A2", "Loafer"), shoe("A3", ""))
    shop.obf(cosmetic("12345678", "Lip Balm"), cosmetic("12345679", "Toothpaste"))

    counts = ingest.counts(session)

    abo, obf, _, virtual = counts.values()
    assert abo["원본"] == 3
    assert abo["  뺀 것: 이름 없음"] == 1
    assert (abo["중복 제거 뒤"], abo["태깅 완료"], abo["검색 가능"]) == (1, 1, 1)
    assert obf["  뺀 것: 우리 카테고리에 없는 제품"] == 1
    assert obf["검색 가능"] == 1
    assert virtual["검색 가능"] == 1


def test_가격_없는_상품은_가격_조건과_세일에서_빠지고_뒤에_온다(
    client: TestClient, session: Session, shop: Shop
) -> None:
    session.add(product(name="셔츠", kind=ProductKind.VIRTUAL_SELLER))
    session.commit()
    shop.abo(shoe("A1", "Loafer"))

    for sort in ("popular", "new", "price_asc", "discount"):
        assert names(client, sort=sort) == ["셔츠", "Loafer"]
    assert names(client, min_price=0) == ["셔츠"]
    assert names(client, max_price=999_999) == ["셔츠"]
    assert names(client, sale=True) == []
    body = client.get("/api/products").json()
    assert (body["total"], body["real_total"]) == (2, 1)


def test_애매한_짝은_검토_목록에_가고_사람이_정한_대로_묶인다(
    client: TestClient, session: Session, shop: Shop
) -> None:
    rows = [
        shoe("A1", "Loafer"),
        shoe("A2", "Other Loafer", 3, model_number=[{"value": "W2"}]),
        shoe("A3", "Boot", 2, model_number=[{"value": "W3"}]),
    ]
    shop.abo(*rows)
    assert len(items(client)) == 3
    pair = session.scalars(select(DuplicateReview)).one()
    assert (pair.one, pair.other) == ("A1@amazon.com", "A2@amazon.com")

    ingest.decide(session, ABO, pair.other, pair.one, same=True)
    ingest.run(ABO, "register")

    assert {i["name"] for i in items(client)} == {"Loafer", "Boot"}
    shop.abo(*rows)  # 다시 돌려도 사람이 정한 것이 남는다
    assert len(items(client)) == 2


def test_번호나_모델이_같아도_사진이_다르면_사람에게_넘긴다(
    client: TestClient, session: Session, shop: Shop
) -> None:
    """나라마다 대표로 보이는 색이 달라서, 번호만 보고 묶으면 다른 색이 섞인다."""
    shop.abo(
        shoe("A1", "Loafer", color=[]),
        shoe("A1", "Mocassin", 2, color=[], domain_name="amazon.fr"),
        shoe("A2", "Boot", model_number=[{"value": "W2"}]),
        shoe("A3", "Boot", 2, model_number=[{"value": "W2"}]),
    )
    assert len(items(client)) == 2
    reasons = set(session.scalars(select(DuplicateReview.reason)))
    assert reasons == {"상품 번호는 같은데 사진이 다름"}


def test_묶였다가_갈라져도_상품을_함께_쓰지_않는다(
    client: TestClient, shop: Shop
) -> None:
    old, new = shoe("A2", "Loafer"), shoe("A1", "Mocassin")
    shop.abo(old)
    shop.abo(new, old)
    assert len(items(client)) == 1
    shop.abo(shoe("A1", "Mocassin", 3, model_number=[{"value": "W2"}]), old)
    assert {item["name"] for item in items(client)} == {"Loafer", "Mocassin"}


def test_다르다고_정한_짝은_다시_묻지_않는다(session: Session, shop: Shop) -> None:
    rows = [
        shoe("A1", "Loafer"),
        shoe("A2", "Other", 3, model_number=[{"value": "W2"}]),
    ]
    shop.abo(*rows)
    ingest.decide(session, ABO, "A1@amazon.com", "A2@amazon.com", same=False)
    shop.abo(*rows)

    session.expire_all()
    assert session.scalars(select(DuplicateReview.same)).all() == [False]


@pytest.mark.parametrize(
    ("other", "products", "pairs"),
    [
        ({"ingredients_text": "AQUA, glycerin."}, 1, 0),
        ({"quantity": "0,05 L"}, 1, 0),
        ({"quantity": "100 ml"}, 2, 0),
        ({"quantity": "2 x 50 ml"}, 2, 0),
        ({"ingredients_text": "Aqua, Parfum"}, 2, 1),
        ({"quantity": ""}, 2, 1),
        ({"brands": "Nivea"}, 2, 0),
        ({"product_name": "Hand Cream Rose"}, 2, 0),
    ],
    ids=[
        "모두 같음",
        "단위만 다름",
        "용량",
        "묶음",
        "성분",
        "용량 모름",
        "브랜드",
        "이름",
    ],
)
def test_화장품은_브랜드_이름_용량_성분으로_묶는다(
    client: TestClient,
    session: Session,
    shop: Shop,
    other: Row,
    products: int,
    pairs: int,
) -> None:
    shop.obf(
        cosmetic("12345678", "Hand Cream"),
        cosmetic("12345679", "Dove hand cream") | other,
    )

    assert len(items(client)) == products
    assert len(session.scalars(select(DuplicateReview)).all()) == pairs


def test_바뀐_상품만_고치고_찜과_고친_속성은_남는다(
    client: TestClient, session: Session, shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    read: list[str] = []
    tag = tagger.read

    def watch(source: Source, meter: Meter) -> dict[TagSource, Reading]:
        read.append(source.text)
        return tag(source, meter)

    monkeypatch.setattr(tagger, "read", watch)
    shop.abo(shoe("A1", "Loafer", color=[]), shoe("A2", "Boot", 2))
    before = {i["name"]: i["id"] for i in items(client)}
    session.add(
        TagReview(
            product_id=session.scalars(
                select(Product.id).where(Product.name == "Loafer")
            ).one(),
            attribute="moods",
            reason="low_confidence",
        )
    )
    session.commit()
    fix(session, before["Loafer"], "moods", ["formal"])
    read.clear()
    shop.fetched.clear()

    shop.abo(shoe("A1", "New Loafer", color=[]), shoe("A2", "Boot", 2))

    after = {i["name"]: i for i in items(client)}
    assert after["New Loafer"]["id"] == before["Loafer"]
    assert after["New Loafer"]["attributes"]["moods"] == ["formal"]
    assert (after["Boot"]["id"], len(after)) == (before["Boot"], 2)
    assert shop.fetched == []  # 받은 사진은 다시 받지 않는다
    assert read == ["New Loafer"]


def test_공급처에서_사라진_상품은_빠진다(client: TestClient, shop: Shop) -> None:
    shop.abo(shoe("A1", "Loafer"), shoe("A2", "Boot", 2))
    shop.abo(shoe("A1", "Loafer"))
    assert names(client) == ["Loafer"]


def test_덜_받은_파일로는_상품을_지우지_않는다(client: TestClient, shop: Shop) -> None:
    shop.abo(*(shoe(f"A{n}", f"Shoe {n}", None) for n in range(3)))
    with pytest.raises(ValueError, match="줄었다"):
        shop.abo(shoe("A0", "Shoe 0", None))
    assert len(items(client)) == 3


def test_실패한_사진은_다시_돌리면_채워진다(
    client: TestClient,
    session: Session,
    shop: Shop,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fetch = photos.fetch

    def broken(url: str) -> bytes:
        raise TimeoutError("답이 없음")

    monkeypatch.setattr(photos, "fetch", broken)
    shop.abo(shoe("A1", "Loafer"))
    assert items(client)[0]["image_url"] is None
    assert (
        session.scalars(select(AboItem.photo_error)).one() == "TimeoutError: 답이 없음"
    )

    monkeypatch.setattr(photos, "fetch", fetch)
    ingest.run(ABO, "photos")
    assert items(client)[0]["image_url"]


@pytest.mark.parametrize(
    "data", [b"<script>", b"x" * (photos.MAX_BYTES + 1)], ids=["사진 아님", "너무 큼"]
)
def test_사진이_아닌_파일은_저장하지_않는다(
    client: TestClient, shop: Shop, monkeypatch: pytest.MonkeyPatch, data: bytes
) -> None:
    monkeypatch.setattr(photos, "urlopen", lambda *_, **__: BytesIO(data))
    monkeypatch.setattr(photos, "fetch", REAL_FETCH)
    shop.abo(shoe("A1", "Loafer"))
    assert items(client)[0]["image_url"] is None
    assert not [p for p in photos.PHOTOS.rglob("*") if p.is_file()]


REAL_FETCH = photos.fetch


def test_폴더_밖을_가리키는_이름은_거절한다(shop: Shop) -> None:
    for url in (
        "/api/product-photos/../../secret.png",
        "/api/product-images/../models.py",
        "https://example.com/a.jpg",
    ):
        with pytest.raises(ValueError, match="상품 사진 주소"):
            file_of(url)
    with pytest.raises(ValueError, match="상품 번호"):
        shop.abo(shoe("../../A1", "Loafer"))


def test_출처_하나를_통째로_내린다(
    client: TestClient, session: Session, shop: Shop
) -> None:
    shop.abo(shoe("A1", "Loafer"))
    shop.obf(cosmetic("12345678", "Lip Balm"))
    assert ingest.remove(session, ABO) == 1

    assert names(client) == ["Lip Balm"]
    assert session.scalars(select(AboItem)).all() == []
    assert not (photos.PHOTOS / ABO).exists()


def test_고친_OBF_데이터를_라이선스와_함께_내려받는다(
    client: TestClient, shop: Shop
) -> None:
    shop.abo(shoe("A1", "Loafer"))
    shop.obf(
        cosmetic("12345678", "Lip Balm"),
        cosmetic("0012345678", "Lip Balm 2"),
        cosmetic("12345679", "Toothpaste"),
    )

    response = client.get("/api/open-data/open-beauty-facts.jsonl")

    first, *rows = [json.loads(line) for line in response.text.splitlines()]
    assert first["license"] == "ODbL 1.0"
    assert {r["code"] for r in rows} == {"12345678", "0012345678"}
    assert len({r["group"] for r in rows}) == 1
    assert rows[0]["category"] == "lip"
    assert rows[0]["ingredients"] == "Aqua, Glycerin"
    assert rows[0]["read_ingredients"] == [["Aqua", "Water"], ["Glycerin", "Glycerin"]]
    assert "Loafer" not in response.text


def test_앞면_사진은_옛_형식과_새_형식_모두_찾는다(
    session: Session, shop: Shop
) -> None:
    shop.obf(
        cosmetic("12345678", "Lip Balm", images={"front_en": {"imgid": "3"}}),
        cosmetic(
            "12345679",
            "Face Cream",
            images={"selected": {"front": {"fr": {"imgid": 7}}}},
        ),
    )
    urls = [i.data.photo_url for i in session.scalars(select(ObfItem)) if i.data]
    assert {str(url).split("/data")[1] for url in urls} == {
        "/000/001/234/5678/3.400.jpg",
        "/000/001/234/5679/7.400.jpg",
    }


def test_저장소에_없는_화장품_사진은_사진_서버에서_받는다(
    client: TestClient, session: Session, shop: Shop
) -> None:
    rows = [
        cosmetic("12345678", "Lip Balm", images={"front_en": {"imgid": "3"}}),
        cosmetic("12345679", "Face Cream", images={"front_en": {"imgid": "7"}}),
    ]
    path = "/images/products/000/001/234/5678/3.400.jpg"
    shop.on_server[path] = 429, b""
    with pytest.raises(RuntimeError, match="거절"):
        shop.obf(*rows)

    shop.on_server[path] = 200, photo("#7a5238")
    ingest.run(OBF, "photos")
    found = {item["name"]: bool(item["image_url"]) for item in items(client)}
    assert found == {"Lip Balm": True, "Face Cream": False}
    errors = session.scalars(select(ObfItem.photo_error)).all()
    assert "OSError: HTTP Error 404" in errors


def test_같은_립이어도_호수를_모르면_사람에게_넘긴다(
    client: TestClient, session: Session, shop: Shop
) -> None:
    shop.obf(cosmetic("12345678", "Lip Tint"), cosmetic("12345679", "Lip Tint"))
    assert len(items(client)) == 2
    assert len(session.scalars(select(DuplicateReview)).all()) == 1


# ---------- 전성분을 추천에 잇기

SCENTED = "Aqua, Glycerin, Parfum (Limonene)"


def care(client: TestClient, *exclude: str) -> tuple[dict[str, Any], int]:
    """성분 추천에 나온 상품(이름 → 항목)과, 확인하지 못해 뺀 상품 수."""
    response = client.post(
        "/api/cosmetics/recommendations",
        json={"changes": [{"op": "exclude", "value": value} for value in exclude]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["unknown"] == []
    return {i["product"]["name"]: i for i in body["items"]}, body["unverified"]


def written(item: dict[str, Any]) -> list[str]:
    return [row["raw_name"] for row in item["ingredients"]]


def test_실제_화장품도_성분으로_찾고_출처가_나온다(
    client: TestClient, shop: Shop
) -> None:
    shop.abo(shoe("A1", "Loafer"))
    shop.obf(cosmetic("12345678", "Face Cream"))

    found, unverified = care(client)

    assert (set(found), unverified) == ({"Face Cream"}, 0)
    item = found["Face Cream"]
    assert item["product"]["kind"] == "real"
    assert [row["name"] for row in item["ingredients"]] == ["정제수", "글리세린"]
    source = item["source"]
    assert (source["label"], source["license"]) == ("Open Beauty Facts", "ODbL 1.0")
    assert source["url"].endswith("/12345678")
    assert source["sample"] is False
    assert source["fetched_on"]


def test_실제_화장품에서도_뺀_성분이_든_상품이_나오지_않는다(
    client: TestClient, shop: Shop
) -> None:
    shop.obf(
        cosmetic("12345678", "Face Cream"),
        cosmetic("12345679", "Rose Hand Cream", ingredients_text=SCENTED),
        cosmetic("12345680", "Lip Tint", ingredients_text="Aqua [+/- Parfum]"),
        cosmetic("12345681", "Odd Hand Cream", ingredients_text="Aqua, Secret Extract"),
        cosmetic("12345682", "Empty Hand Cream", ingredients_text="Ingredients: -"),
    )

    every, unverified = care(client)
    assert (set(every), unverified) == (
        {"Face Cream", "Rose Hand Cream", "Lip Tint", "Odd Hand Cream"},
        1,  # 읽을 이름이 없는 글은 성분을 확인한 것이 아니다
    )
    assert set(care(client, "리모넨")[0]) == {"Face Cream", "Lip Tint"}
    # 모르는 이름이 섞인 것은 향료가 없다고 말하지 않고 확인하지 못한 것으로 센다
    found, unverified = care(client, "향료")
    assert (set(found), unverified) == ({"Face Cream"}, 2)


def test_원문이_바뀌면_성분도_바뀌고_그대로면_건드리지_않는다(
    client: TestClient, shop: Shop, capsys: pytest.CaptureFixture[str]
) -> None:
    others = [
        cosmetic("12345679", "Hand Cream"),
        cosmetic("12345680", "Body Oil", ingredients_text="Ingredients: -"),
    ]
    shop.obf(cosmetic("12345678", "Face Cream"), *others)
    assert "전성분이 바뀐 상품 3개" in capsys.readouterr().out
    assert set(care(client, "향료")[0]) == {"Face Cream", "Hand Cream"}

    changed = cosmetic("12345678", "Face Cream", ingredients_text=SCENTED)
    shop.obf(changed, *others)
    assert "전성분이 바뀐 상품 1개" in capsys.readouterr().out
    assert set(care(client, "향료")[0]) == {"Hand Cream"}
    assert written(care(client)[0]["Face Cream"]) == [
        "Aqua",
        "Glycerin",
        "Parfum",
        "Limonene",
    ]

    shop.obf(changed, *others)
    assert "전성분이 바뀐 상품 0개" in capsys.readouterr().out


def test_이미_등록한_상품도_등록만_다시_돌리면_성분이_들어간다(
    client: TestClient, session: Session, shop: Shop
) -> None:
    shop.obf(cosmetic("12345678", "Face Cream"))
    session.execute(delete(IngredientList))  # 잇기 전에 등록한 상품
    session.commit()
    assert care(client) == ({}, 1)

    ingest.run(OBF, "register")

    assert set(care(client)[0]) == {"Face Cream"}


def test_원문이_사라지거나_상품을_내리면_성분도_없어진다(
    client: TestClient, session: Session, shop: Shop
) -> None:
    first, second = cosmetic("12345678", "Face Cream"), cosmetic("12345679", "Body Oil")
    shop.obf(first, second)
    # 글자는 있지만 정리하면 빈 글이다. 상품은 남고 성분은 확인하지 못한 것이 된다
    shop.obf(first, second | {"ingredients_text": "\0"})
    assert {item["name"] for item in items(client)} == {"Face Cream", "Body Oil"}
    found, unverified = care(client)
    assert (set(found), unverified) == ({"Face Cream"}, 1)

    shop.obf(first, second | {"ingredients_text": ""})  # 공급처에서 사라진 것으로 본다
    assert {item["name"] for item in items(client)} == {"Face Cream"}
    found, unverified = care(client)
    assert (set(found), unverified) == ({"Face Cream"}, 0)

    assert ingest.remove(session, OBF) == 1
    assert care(client) == ({}, 0)
    assert session.scalars(select(IngredientList.product_id)).all() == []
    assert session.scalars(select(ProductIngredient.product_id)).all() == []


def test_묶여서_대표가_바뀌면_대표의_성분을_쓴다(
    client: TestClient, shop: Shop
) -> None:
    late = cosmetic("12345679", "Hand Cream")
    shop.obf(late)
    [before] = items(client)
    # 표기만 다른 같은 성분이라 하나로 묶이고, 번호가 앞선 쪽이 대표가 된다
    early = cosmetic("12345678", "Hand Cream", ingredients_text="AQUA, glycerin")
    shop.obf(early, late)

    [after] = items(client)
    assert after["id"] == before["id"]
    found, unverified = care(client, "향료")
    assert unverified == 0
    assert written(found["Hand Cream"]) == ["AQUA", "glycerin"]
    assert found["Hand Cream"]["source"]["url"].endswith("/12345678")

    shop.obf(early | {"quantity": "100 ml"}, late)  # 다시 갈라진다
    assert len(items(client)) == 2
    assert care(client)[1] == 0


def test_묶인_줄끼리_성분이_다르면_확인하지_못한_것이다(
    client: TestClient, shop: Shop
) -> None:
    """대표에만 향료가 없으면, 향료를 뺐는데 향료가 든 상품이 나올 수 있다."""
    one = cosmetic("12345678", "Face Cream")
    same_barcode = cosmetic("0012345678", "Face Cream")
    shop.obf(one | {"ingredients_text": SCENTED}, same_barcode)
    assert len(items(client)) == 1
    assert care(client) == ({}, 1)

    shop.obf(one | {"ingredients_text": "Glycerin; Water"}, same_barcode)
    assert set(care(client, "향료")[0]) == {"Face Cream"}  # 순서와 표기만 다르다
