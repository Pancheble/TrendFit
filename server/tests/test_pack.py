"""실제 상품과 코디 묶음 등록. 있는 것은 바꾸지 않고, 어긋나면 하나도 넣지 않는다."""

import csv
import hashlib
from datetime import date
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_products import product

from app.catalog import photos
from app.catalog.marketplace import CATALOG, CatalogEntry
from app.catalog.models import Product
from app.catalog.virtual import lab
from app.contract import (
    Attributes,
    Category,
    ColorName,
    Gender,
    Material,
    ProductKind,
)
from app.outfit.models import Outfit
from app.outfit.pack import (
    Known,
    PlannedItem,
    PlannedOutfit,
    add_outfits,
    add_products,
    store_photos,
)

KNIT, JEANS = 1, 2


def entry(number: int, category: str) -> CatalogEntry:
    [made] = CATALOG.validate_python(
        [
            {
                "source_url": f"https://www.musinsa.com/products/{number}",
                "category": category,
                "fetched_on": "2026-12-29",
                "name": f"상품 {number}",
                "image_url": f"https://image.msscdn.net/{number}.jpg",
                "price": 10_000,
                "detail_image_urls": [f"https://image.msscdn.net/{number}-2.jpg"],
            }
        ]
    )
    return made


ENTRIES = [entry(KNIT, "top"), entry(JEANS, "bottom")]
IDS = [e.to_product().id for e in ENTRIES]


def look(name: str = "니트와 청바지") -> tuple[list[PlannedOutfit], list[PlannedItem]]:
    outfit = PlannedOutfit(id=uuid4(), name=name, position=0)
    return [outfit], [
        PlannedItem(outfit_id=outfit.id, position=i, product_id=id)
        for i, id in enumerate(IDS)
    ]


def test_없는_상품만_넣고_있는_상품은_그대로_둔다(
    session: Session, client: TestClient
) -> None:
    old = ENTRIES[0].to_product()
    old.name, old.brand, old.list_price = "전에 고친 이름", "확인한 브랜드", 15_000
    session.add(old)
    session.commit()
    known = [Known(source_url=e.source_url, brand="묶음의 브랜드") for e in ENTRIES]

    assert add_products(session, ENTRIES, known) == (1, 1)
    session.commit()
    assert add_products(session, ENTRIES, known) == (0, 2)

    kept, new = (client.get(f"/api/products/{id}").json() for id in IDS)
    assert (kept["name"], kept["brand"], kept["list_price"]) == (
        "전에 고친 이름",
        "확인한 브랜드",
        15_000,
    )
    assert new["brand"] == "묶음의 브랜드"
    # 재고를 지어내지 않는다
    assert (new["stock"], new["stock_known"]) == (0, False)
    assert client.get("/api/products").json()["total"] == 2


def test_모르던_성별은_채우고_아는_성별은_바꾸지_않는다(session: Session) -> None:
    known = [Known(source_url=e.source_url, gender=Gender.MALE) for e in ENTRIES]
    first, second = (e.to_product() for e in ENTRIES)
    second.gender = Gender.UNISEX
    session.add_all([first, second])
    session.commit()

    assert add_products(session, ENTRIES, known) == (0, 2)
    session.commit()

    assert [session.get_one(Product, id).gender for id in IDS] == [
        Gender.MALE,
        Gender.UNISEX,
    ]


def test_모르던_가격과_색은_채우고_아는_값은_바꾸지_않는다(session: Session) -> None:
    entries = [
        e.model_copy(update={"name": f"{e.name} 블랙", "list_price": 12_000})
        for e in ENTRIES
    ]
    first, second = (e.to_product() for e in entries)
    first.price = first.list_price = None
    first.fetched_on = date(2026, 12, 30)
    first.attributes = Attributes(category=Category.TOP, materials=(Material.WOOL,))
    second.price, second.list_price = 9_000, None
    second.attributes = Attributes(category=Category.BOTTOM, color=lab(ColorName.WHITE))
    session.add_all([first, second])
    session.commit()

    assert add_products(session, entries) == (0, 2)
    session.commit()

    filled, kept = (session.get_one(Product, id) for id in IDS)
    # 가격은 본 날과 함께 적는다. 다른 속성은 지우지 않는다
    assert (filled.price, filled.list_price) == (10_000, 12_000)
    assert filled.fetched_on == date(2026, 12, 29)
    assert filled.attributes.materials == (Material.WOOL,)
    assert filled.attributes.color and filled.attributes.color.name is ColorName.BLACK
    assert (kept.price, kept.list_price) == (9_000, None)
    assert kept.attributes.color and kept.attributes.color.name is ColorName.WHITE


def test_같은_주소가_다른_번호로_있으면_넣지_않는다(session: Session) -> None:
    session.add(
        product(
            kind=ProductKind.REAL,
            source="musinsa",
            source_url=ENTRIES[0].source_url,
            attributes=Attributes(category=Category.TOP),
        )
    )
    session.commit()
    with pytest.raises(ValueError, match="다른 번호"):
        add_products(session, ENTRIES)


def test_코디는_있는_것_뒤에_붙고_다시_넣어도_늘지_않는다(
    session: Session, client: TestClient
) -> None:
    session.add(Outfit(id=uuid4(), name="전부터 있던 코디", position=3))
    add_products(session, ENTRIES)
    plan = look()

    assert add_outfits(session, *plan) == (1, 0)
    assert add_outfits(session, *plan) == (0, 1)
    session.commit()

    names = [outfit["name"] for outfit in client.get("/api/outfits").json()]
    assert names == ["전부터 있던 코디", "니트와 청바지"]
    [_, made] = client.get("/api/outfits").json()
    assert [item["id"] for item in made["items"]] == [str(id) for id in IDS]
    # 재고를 모르니 여기서 살 수 있는 값은 0이다
    assert (made["total"], made["available_total"]) == (20_000, 0)


def test_어긋나는_코디는_거절한다(session: Session) -> None:
    with pytest.raises(ValueError, match="상품이 없는"):
        add_outfits(session, *look())
    add_products(session, ENTRIES)
    outfits, items = look()
    add_outfits(session, outfits, items)
    with pytest.raises(ValueError, match="같은 이름"):
        add_outfits(session, *look())
    with pytest.raises(ValueError, match="상품이 다른"):
        add_outfits(session, outfits, items[:1])
    assert session.scalar(select(func.count()).select_from(Outfit)) == 1


def test_묶음의_사진을_저장소에_두고_어긋난_것은_이유를_남긴다(
    session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(photos, "PHOTOS", tmp_path / "photos")
    # 먼저 있던 상품은 묶음에 없는 상세 사진을 가질 수 있다
    old = "https://image.msscdn.net/old.jpg"
    first, second = (e.to_product() for e in ENTRIES)
    first.detail_image_urls = [*first.detail_image_urls, old]
    session.add_all([first, second])
    session.commit()
    folder = tmp_path / "pack"
    folder.mkdir()
    out = BytesIO()
    Image.new("RGB", (600, 750), "navy").save(out, "PNG")
    (folder / "1.png").write_bytes(out.getvalue())
    good = hashlib.sha256(out.getvalue()).hexdigest()
    main, more = ENTRIES[0].image_url, ENTRIES[0].detail_image_urls[0]
    rows = [
        (IDS[0], "1.png", main, good),
        (IDS[0], "1.png", old, good),
        (IDS[0], "1.png", more, "0" * 64),
        (IDS[0], "1.png", "https://image.msscdn.net/other.jpg", good),
        (IDS[1], "../밖.png", ENTRIES[1].image_url, good),
        (UUID(int=9), "없는파일.png", main, good),  # 이번에 등록하지 않는 상품
    ]
    with (folder / "image_manifest.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["product_id", "path", "source_url", "sha256"])
        writer.writerows(rows)

    failed = store_photos(session, folder, ENTRIES)

    assert photos.load(main)
    assert photos.load(old)
    assert not photos.local(more).exists()
    # 같은 파일의 두 줄이 실패하면 마지막 이유가 남는다
    assert failed.keys() == {"1.png", "../밖.png"}
    assert "묶음 밖" in failed["../밖.png"]


def test_등록한_상품은_재고를_몰라도_코디로_추천한다(
    session: Session, client: TestClient
) -> None:
    add_products(session, ENTRIES)
    session.commit()

    [found] = client.post("/api/outfits/compose", json={"pinned": [str(IDS[0])]}).json()

    assert [item["id"] for item in found["items"]] == [str(id) for id in IDS]
    assert found["available_total"] == 0
    assert all(p.stock == 0 for p in session.scalars(select(Product)))
