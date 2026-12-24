"""동의, 신체 정보, 내 사진과 가상 얼굴. 시험용 사진은 여기서 만든 단색 그림이다."""

from datetime import UTC, datetime, timedelta
from io import BytesIO
from uuid import UUID

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from test_cart import member
from test_tryon import LIP, OUTFIT, SKIRT, decide, edits, me, start, swap, work

from app.shop.models import Consent
from app.tryon import cleanup, worker
from app.tryon.editor import Look
from app.tryon.models import Photo, TryonJob

__all__ = ["me"]  # 코디와 회원을 준비하는 fixture

BODY = {"height_cm": 170, "weight_kg": 60.5, "shoe_mm": 250}


@pytest.fixture(autouse=True)
def key(monkeypatch: pytest.MonkeyPatch) -> str:
    value = Fernet.generate_key().decode()
    monkeypatch.setenv("PHOTO_KEY", value)
    return value


def picture(format: str = "JPEG", gps: bool = False) -> bytes:
    image = Image.new("RGB", (30, 40), (200, 30, 30))
    exif = Image.Exif()
    if gps:
        exif[0x010F] = "secret-camera"  # 제조사
        exif[0x8825] = {1: "N", 2: (37.0, 33.0, 0.0)}  # 위치
    out = BytesIO()
    image.save(out, format, exif=exif.tobytes())
    return out.getvalue()


def agree(browser: TestClient, kind: str) -> None:
    setup = browser.get("/api/me/tryon-setup").json()
    version = next(c["version"] for c in setup["consents"] if c["kind"] == kind)
    response = browser.post("/api/me/consents", json={"kind": kind, "version": version})
    assert response.status_code == 204


def upload(browser: TestClient, data: bytes | None = None) -> int:
    content = picture() if data is None else data
    return browser.put("/api/me/photo", content=content).status_code


def with_photo(browser: TestClient) -> None:
    agree(browser, "photo")
    assert upload(browser) == 204


def fake(look: Look) -> bytes:
    """모델을 그대로 돌려준다. 결과에 얼굴이 담기는 진짜 편집(#51)처럼."""
    assert look.model
    return b"result:" + look.model.image


def count(session: Session, table: type) -> int:
    session.rollback()
    return session.scalar(select(func.count()).select_from(table)) or 0


def test_신체_정보는_동의를_받고_한_번만_묻는다(
    me: TestClient, session: Session
) -> None:
    setup = me.get("/api/me/tryon-setup").json()
    assert (setup["body"], setup["person"]) == (None, None)
    assert me.put("/api/me/body-profile", json=BODY).status_code == 403
    old = {"kind": "body", "version": "old"}
    assert me.post("/api/me/consents", json=old).status_code == 409

    agree(me, "body")
    agree(me, "body")
    assert me.put("/api/me/body-profile", json=BODY).status_code == 200
    assert me.get("/api/me/tryon-setup").json()["body"] == BODY
    session.rollback()
    consent = session.scalars(select(Consent)).one()
    assert consent.text and consent.version and consent.agreed_at

    # 상품 화면에서 치수를 고쳐도 남고, 지우면 다시 묻는다
    me.put("/api/me/measurements", json={"waist": 70})
    assert me.get("/api/me/tryon-setup").json()["body"] == BODY
    me.delete("/api/me/measurements")
    assert me.get("/api/me/tryon-setup").json()["body"] is None
    # 머릿결, 굵기, 손상 정도는 받지 않는다
    extra = {**BODY, "hair_damage": "많음"}
    assert me.put("/api/me/body-profile", json=extra).status_code == 422


def test_사진은_동의해야_올리고_동의_문구에_기간과_외부_AI가_있다(
    me: TestClient, session: Session
) -> None:
    assert upload(me) == 403
    assert count(session, Photo) == 0
    consents = me.get("/api/me/tryon-setup").json()["consents"]
    text = next(c["text"] for c in consents if c["kind"] == "photo")
    assert "30일" in text and "외부 AI" in text

    agree(me, "body")  # 신체 정보 동의로는 안 된다
    assert upload(me) == 403
    agree(me, "photo")
    assert upload(me) == 204


def test_사진은_암호화하고_부가_정보를_지운다(
    me: TestClient, session: Session, key: str
) -> None:
    agree(me, "photo")
    raw = picture(gps=True)
    assert b"secret-camera" in raw
    assert upload(me, raw) == 204

    stored = session.scalars(select(Photo.data)).one()
    assert b"JFIF" not in stored  # 그대로는 그림이 아니다
    plain = Fernet(key).decrypt(stored)
    assert b"secret-camera" not in plain
    with Image.open(BytesIO(plain)) as image:
        assert (image.format, image.size) == ("JPEG", (30, 40))
        assert not image.getexif()

    response = me.get("/api/me/photo")
    assert response.content == plain
    assert "no-store" in response.headers["cache-control"]


@pytest.mark.parametrize(
    ("data", "status"),
    [
        (b"", 415),
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", 415),
        (picture("GIF"), 415),
        (picture()[:100], 415),
        (b"x" * (10 * 1024 * 1024 + 1), 413),
    ],
    ids=["빈 것", "SVG", "GIF", "깨진 것", "너무 큰 것"],
)
def test_사진이_아니거나_크면_거절한다(
    me: TestClient, session: Session, data: bytes, status: int
) -> None:
    agree(me, "photo")
    assert upload(me, data) == status
    assert count(session, Photo) == 0


def test_PNG와_WEBP도_받는다(me: TestClient) -> None:
    agree(me, "photo")
    for format in ("PNG", "WEBP"):
        assert upload(me, picture(format)) == 204
    assert me.get("/api/me/photo").headers["content-type"] == "image/jpeg"


def test_키가_없으면_평문으로_두지_않고_실패한다(
    me: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    agree(me, "photo")
    monkeypatch.delenv("PHOTO_KEY")
    monkeypatch.delenv("PHOTO_KEY_FILE", raising=False)
    with pytest.raises(RuntimeError, match="PHOTO_KEY"):
        upload(me)
    assert count(session, Photo) == 0


def test_사진_없이_가상_얼굴을_고르면_그_얼굴이_편집까지_간다(
    me: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    edits(monkeypatch, fake)
    url = start(me)
    chosen = me.put(f"{url}/person", json={"person": "face_long"})
    assert chosen.status_code == 200
    work()
    image = me.get(me.get(url).json()["image"]["url"]).content
    face = me.get("/api/faces/face_long.svg")
    assert image == b"result:" + face.content
    assert me.get("/api/me/tryon-setup").json()["person"] == "face_long"
    # 사진을 올리지 않고 사진을 고를 수는 없다
    assert me.put(f"{url}/person", json={"person": "photo"}).status_code == 409


def test_결과도_암호화하고_본인만_본다(
    me: TestClient,
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    edits(monkeypatch, fake)
    with_photo(me)
    url = start(me)
    shown = me.get(url).json()["image"]["url"]
    photo = me.get("/api/me/photo").content
    assert me.get(shown).content == b"result:" + photo
    stored = session.scalars(select(TryonJob.image)).one()
    assert stored is not None and b"result:" not in stored

    other = member("b@example.com")
    for browser, code in ((other, 404), (client, 401)):
        assert browser.get("/api/me/photo").status_code == code
        assert browser.get(shown).status_code == code
        put = browser.put(f"{url}/person", json={"person": "face_long"})
        assert put.status_code == code
    # 남이 지우기를 눌러도 내 것은 그대로다
    assert other.delete("/api/me/photo").status_code == 204
    assert client.delete("/api/me/photo").status_code == 401
    assert me.get("/api/me/photo").content == photo
    assert me.get(shown).status_code == 200


def two_tryons(browser: TestClient) -> list[str]:
    """입어 보기 둘에 처음 이미지, 남긴 결과, 고르기 전 결과를 만든다."""
    first, second = start(browser), start(browser)
    kept = swap(browser, first, SKIRT).json()["candidate"]["job_id"]
    work()
    decide(browser, first, kept, "keep")
    swap(browser, second, LIP, "lip")
    work()
    images = [browser.get(first).json()["image"], browser.get(second).json()["image"]]
    images.append(browser.get(second).json()["candidate"]["image"])
    return [image["url"] for image in images]


def test_바로_지우면_원본과_여러_입어_보기의_결과가_모두_지워진다(
    me: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    edits(monkeypatch, fake)
    other = member("b@example.com")
    with_photo(other)
    theirs = start(other)
    with_photo(me)
    urls = two_tryons(me)

    assert me.delete("/api/me/photo").status_code == 204

    assert (count(session, Photo), count(session, TryonJob)) == (1, 1)  # 남의 것
    assert me.get("/api/me/photo").status_code == 404
    assert [me.get(url).status_code for url in urls] == [404, 404, 404]
    setup = me.get("/api/me/tryon-setup").json()
    assert (setup["person"], setup["photo_expires_at"]) == (None, None)
    assert other.get(other.get(theirs).json()["image"]["url"]).status_code == 200


def test_지운_뒤에도_입어_보기는_열리고_얼굴을_골라_이어간다(
    me: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_photo(me)
    url = start(me)
    job = swap(me, url, SKIRT).json()["candidate"]["job_id"]
    work()
    me.delete("/api/me/photo")

    tryon = me.get(url).json()
    assert (tryon["image"], tryon["candidate"], tryon["image_pending"]) == (
        None,
        None,
        False,
    )
    assert me.put(f"{url}/locks", json={"slots": ["bottom"]}).status_code == 200
    assert decide(me, url, job, "keep").status_code == 409
    me.put(f"{url}/person", json={"person": "face_round"})
    work()
    assert me.get(url).json()["image"]


@pytest.mark.parametrize("remove", ["delete", "replace", "expire"])
def test_만드는_동안_지우면_늦게_끝나도_결과가_남지_않는다(
    me: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
    remove: str,
) -> None:
    with_photo(me)
    url = start(me)

    def removed_while_editing(look: Look) -> bytes:
        if remove == "delete":
            assert me.delete("/api/me/photo").status_code == 204
        elif remove == "replace":
            assert upload(me) == 204
        else:
            age(session, days=31)
            cleanup.run()
        return fake(look)

    edits(monkeypatch, removed_while_editing)
    swap(me, url, SKIRT)
    work()
    assert count(session, TryonJob) == 0


def test_지운_사진의_작업은_사진_없이_그리지_않는다(
    me: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    edits(monkeypatch, fake)
    with_photo(me)
    url = start(me)
    job = swap(me, url, SKIRT).json()["candidate"]["job_id"]
    me.delete("/api/me/photo")
    worker.process(UUID(job))  # 큐에 남아 있던 번호가 뒤늦게 전달된다
    assert count(session, TryonJob) == 0


def age(session: Session, days: float) -> None:
    session.rollback()
    session.execute(
        update(Photo).values(created_at=datetime.now(UTC) - timedelta(days=days))
    )
    session.commit()


def test_30일이_지난_원본과_결과는_자동으로_지워진다(
    me: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    edits(monkeypatch, fake)
    with_photo(me)
    urls = two_tryons(me)

    age(session, days=29.9)
    assert cleanup.run() == 0
    assert me.get(urls[0]).status_code == 200

    age(session, days=30)
    assert me.get("/api/me/photo").status_code == 404  # 지우기 전에도 안 보인다
    assert cleanup.run() == 1

    assert (count(session, Photo), count(session, TryonJob)) == (0, 0)
    assert [me.get(url).status_code for url in urls] == [404, 404, 404]


def test_모습을_바꾸면_예전_모습으로_만들던_것은_버린다(
    me: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    created = me.post("/api/tryons", json={"outfit_id": str(OUTFIT)}).json()
    url = f"/api/tryons/{created['id']}"
    me.put(f"{url}/person", json={"person": "face_round"})
    changed: list[bool] = []

    def change_while_editing(look: Look) -> bytes:
        if not changed:
            changed.append(True)
            me.put(f"{url}/person", json={"person": "face_long"})
            work()  # 새것이 먼저 끝난다
        return fake(look)

    edits(monkeypatch, change_while_editing)
    work()
    shown = me.get(me.get(url).json()["image"]["url"]).content
    assert shown == b"result:" + me.get("/api/faces/face_long.svg").content
