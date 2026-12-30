"""입혀 볼 사진 준비. 바깥에는 접속하지 않고 받는 곳만 바꿔 끼운다."""

from email.message import Message
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session
from test_products import product

from app.catalog import fitting, photos, tagging
from app.catalog.models import Product, ProductSize
from app.contract import Attributes, Category, ProductKind

PAGE = "https://www.musinsa.com/products/1"
MAIN = "https://image.msscdn.net/a/main.jpg?w=1200"
FRONT = "https://image.msscdn.net/a/front.jpg?w=1200"


def picture(size: tuple[int, int] = (600, 750), color: str = "navy") -> bytes:
    out = BytesIO()
    Image.new("RGB", size, color).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture(autouse=True)
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(photos, "PHOTOS", tmp_path / "photos")
    monkeypatch.setattr(fitting, "PHOTOS", tmp_path / "photos")
    monkeypatch.setattr(fitting, "PAUSE", 0)
    return tmp_path


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    urls: list[str] = []

    def fetch(url: str) -> bytes:
        urls.append(url)
        return picture()

    monkeypatch.setattr(fitting, "fetch", fetch)
    return urls


def real(session: Session, **extra: Any) -> Product:
    values: dict[str, Any] = {
        "kind": ProductKind.REAL,
        "name": "와이드 데님",
        "source": "musinsa",
        "source_url": PAGE,
        "price": 50_000,
        "image_url": MAIN,
        "detail_image_urls": [FRONT],
        "attributes": Attributes(category=Category.BOTTOM),
    }
    row = product(**values | extra)
    session.add(row)
    session.commit()
    return row


def choices(folder: Path, url: str, file: str = "") -> Path:
    path = folder / "choices.csv"
    path.write_text(
        f"source_url,image_url,file\n{PAGE},{url},{file}\n", encoding="utf-8"
    )
    return path


def test_고른_사진을_받아_두면_입어_볼_수_있고_다시_받지_않는다(
    session: Session, folder: Path, asked: list[str], client: TestClient
) -> None:
    row = real(session)
    assert (row.garment_photo, row.tryable) == (None, False)

    for _ in range(2):
        wanted = fitting.chosen(session, choices(folder, FRONT))
        assert fitting.run(session, wanted) == {}

    assert asked == [FRONT]
    assert row.fitting_photo and row.fitting_photo.startswith(photos.PHOTOS_URL)
    assert photos.load(row.fitting_photo) == photos.load(FRONT)  # 같은 파일이다
    # 재고를 몰라 살 수는 없지만 입어 볼 수는 있다
    shown = client.get(f"/api/products/{row.id}").json()
    assert (shown["stock"], shown["stock_known"]) == (0, False)
    assert not row.buyable


def test_재고가_0인_것과_모르는_것을_나눈다(
    session: Session, client: TestClient
) -> None:
    sold_out = real(session, sizes=[ProductSize(size="M", position=0, stock=0)])
    shown = client.get(f"/api/products/{sold_out.id}").json()
    assert (shown["stock"], shown["stock_known"]) == (0, True)


def test_이미_받아_둔_파일은_접속하지_않고_쓴다(
    session: Session, folder: Path, asked: list[str]
) -> None:
    row = real(session)
    (folder / "front.jpg").write_bytes(picture(color="red"))
    wanted = fitting.chosen(session, choices(folder, FRONT, "front.jpg"))
    assert fitting.run(session, wanted) == {}
    assert asked == []
    assert row.tryable


def test_입은_사진은_신발_위에서_자르고_원래_사진은_그대로_둔다(
    session: Session, folder: Path, asked: list[str]
) -> None:
    row = real(session)
    path = folder / "choices.csv"

    def run(top: str) -> dict[str, str]:
        path.write_text(
            f"source_url,image_url,file,top\n{PAGE},{FRONT},,{top}\n", encoding="utf-8"
        )
        return fitting.run(session, fitting.chosen(session, path))

    def height(url: str) -> int:
        with Image.open(BytesIO(photos.load(url))) as image:
            return image.height

    assert run("80") == {}
    assert row.fitting_photo
    assert (height(row.fitting_photo), height(FRONT)) == (600, 750)
    # 너무 많이 자르거나 없는 비율이면 전에 준비한 사진을 그대로 둔다
    before = row.fitting_photo
    assert "작다" in run("40")[PAGE]
    assert "1~100" in run("0")[PAGE]
    assert row.fitting_photo == before
    assert run("") == {}  # 비우면 다 쓴다
    assert height(row.fitting_photo) == 750
    assert asked == [FRONT]


def test_남은_상품은_대표_사진으로_준비한다(session: Session, asked: list[str]) -> None:
    real(session)
    assert fitting.run(session, fitting.rest(session)) == {}
    assert asked == [MAIN]
    assert fitting.rest(session) == []


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        (b"<html>", "UnidentifiedImageError"),
        (picture()[:300], "OSError"),
        (picture((300, 400)), "작다"),
        (picture((500, 4000)), "너무 긴"),
    ],
)
def test_못_쓰는_사진은_이유를_남기고_입어_볼_수_없다(
    session: Session, monkeypatch: pytest.MonkeyPatch, raw: bytes, reason: str
) -> None:
    row = real(session)
    monkeypatch.setattr(fitting, "fetch", lambda url: raw)
    failed = fitting.run(session, fitting.rest(session))
    assert reason in failed[PAGE]
    assert not row.tryable
    assert not photos.local(MAIN).exists()


def test_다른_상품의_사진과_모르는_서버는_받지_않는다(
    session: Session, folder: Path, asked: list[str]
) -> None:
    real(session, detail_image_urls=["https://example.com/front.jpg"])
    for url in (FRONT, "https://example.com/front.jpg"):
        wanted = fitting.chosen(session, choices(folder, url))
        assert PAGE in fitting.run(session, wanted)
    assert asked == []


def test_서버가_거절하면_나머지도_부탁하지_않는다(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    def refuse(url: str) -> bytes:
        asked.append(url)
        raise HTTPError(url, 403, "Forbidden", Message(), None)

    real(session)
    real(session, source_url=PAGE + "2")
    monkeypatch.setattr(fitting, "fetch", refuse)
    with pytest.raises(fitting.Refused):
        fitting.run(session, fitting.rest(session))
    assert len(asked) == 1


def test_태깅과_같은_함수로_읽고_깨진_파일은_실패한다(folder: Path) -> None:
    drawn = "/api/product-images/pants-navy-solid.png"
    assert tagging.load_image(drawn) == photos.load(drawn)

    path = photos.local(MAIN)
    path.parent.mkdir(parents=True)
    path.write_bytes(picture()[:300])
    with pytest.raises(ValueError, match="열리지 않는"):
        photos.load(MAIN)
    with pytest.raises(FileNotFoundError):
        photos.load(FRONT)
    with pytest.raises(ValueError):
        photos.load("/api/product-photos/../../secret.jpg")
