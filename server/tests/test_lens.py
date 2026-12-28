"""렌즈로 넣은 내 옷. 시험용 사진은 여기서 만든 두 색 그림이다."""

import logging
from io import BytesIO
from typing import Any
from uuid import UUID, uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from test_cart import member
from test_orders import FakeToss, bank, confirm
from test_orders import start as pay
from test_photo import agree, count, key, picture, with_photo
from test_tryon import (
    LIP,
    PANTS,
    SHORTS,
    SKIRT,
    TOP,
    actions,
    add,
    decide,
    edits,
    held,
    me,
    start,
    swap,
    work,
    worn,
)

from app.catalog.models import Product
from app.catalog.virtual import lab
from app.contract import Attributes, Category, ColorName, ProductKind
from app.reco import home, ranking
from app.reco.log import Slot
from app.search import index
from app.shop.models import User
from app.tryon import cleanup, lens, storage
from app.tryon.editor import Look
from app.tryon.models import Clothing, TryonJob

__all__ = ["bank", "key", "me"]  # 가져와 쓰는 fixture

WHITE, BLUE, RED = (238, 236, 230), (74, 123, 190), (180, 44, 52)


def shot(*colors: tuple[int, int, int]) -> bytes:
    """흰 바탕에 옷을 하나씩 나란히 둔 사진. 하나면 세로, 둘이면 가로다."""
    image = Image.new("RGB", (60 * max(len(colors), 1), 80), WHITE)
    for i, color in enumerate(colors):
        image.paste(color, (60 * i + 12, 12, 60 * i + 48, 68))
    out = BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def read(browser: TestClient, photo: bytes) -> Any:
    return browser.post("/api/me/clothes/read", content=photo)


def register(
    browser: TestClient, slot: str = "bottom", color: str | None = "blue"
) -> dict[str, Any]:
    params = {"slot": slot} | ({"color": color} if color else {})
    photo = shot(BLUE)
    response = browser.post("/api/me/clothes", params=params, content=photo)
    assert response.status_code == 201, response.text
    data: dict[str, Any] = response.json()
    return data


def wear(browser: TestClient, url: str, mine: str, job_id: UUID | None = None) -> Any:
    body = {"job_id": str(job_id or uuid4()), "clothing_id": mine}
    return browser.post(f"{url}/clothes", json=body)


def put_on(browser: TestClient, url: str, slot: str = "bottom") -> dict[str, Any]:
    """내 옷을 등록하고 칸에 넣어 남긴다."""
    mine = register(browser, slot)
    job = wear(browser, url, mine["id"]).json()["candidate"]["job_id"]
    work()
    assert decide(browser, url, job, "keep").status_code == 200
    return mine


def in_slots(tryon: dict[str, Any]) -> dict[str, str]:
    return {s["slot"]: s["mine"]["id"] for s in tryon["slots"] if s["mine"]}


def drawn(look: Look) -> bytes:
    """진짜 편집(#51)처럼 결과에 내 옷과 내 모습이 담긴다."""
    model = look.model.image if look.model else b""
    return b"result:" + model + b"".join(look.photos.values())


def test_알아본_종류와_색이_예시라는_표시와_함께_나오고_사진은_저장하지_않는다(
    me: TestClient, session: Session
) -> None:
    agree(me, "photo")
    assert read(me, shot(BLUE)).json() == {
        "found": [{"slot": "bottom", "color": "blue"}],
        "sample": True,
    }
    assert count(session, Clothing) == 0


def test_옷이_없거나_여러_벌이면_그렇다고_답한다(me: TestClient) -> None:
    agree(me, "photo")
    assert read(me, shot()).json()["found"] == []
    assert read(me, shot(RED, BLUE)).json()["found"] == [
        {"slot": "top", "color": "red"},
        {"slot": "bottom", "color": "blue"},
    ]


def test_알아보는_곳만_바꿔_끼우면_그_답이_나온다(
    me: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = [lens.Found(slot=Slot.SHOES, color=None)]
    real = lens.LensReading(found=found, sample=False)
    monkeypatch.setattr(lens, "read", lambda jpeg: real)
    agree(me, "photo")
    assert read(me, shot(BLUE)).json() == {
        "found": [{"slot": "shoes", "color": None}],
        "sample": False,
    }


def test_고친_종류와_색으로_등록되고_맞는_칸에_들어간다(
    me: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    edits(monkeypatch, drawn)
    agree(me, "photo")
    url = start(me)
    before = me.get(url).json()
    # 예시는 하의라고 했지만 아우터로 고쳤다
    mine = register(me, "outer", None)
    assert (mine["slot"], mine["color"]) == ("outer", None)
    assert me.get("/api/me/clothes").json() == [mine]

    job_id = uuid4()
    for _ in range(2):  # 같은 요청이 다시 와도 작업은 하나다
        asked = wear(me, url, mine["id"], job_id)
        assert asked.status_code == 202
    candidate = asked.json()["candidate"]
    assert (candidate["slot"], candidate["mine"]) == ("outer", mine)
    assert in_slots(asked.json()) == {}  # 고르기 전에는 지금 모습이 그대로다
    work()
    kept = decide(me, url, candidate["job_id"], "keep").json()

    assert in_slots(kept) == {"outer": mine["id"]}
    assert worn(kept) == worn(before) | {"outer": None}  # 다른 칸은 그대로다
    photo = me.get(mine["photo_url"]).content
    assert me.get(kept["image"]["url"]).content == b"result:" + photo
    assert wear(me, url, mine["id"]).status_code == 409  # 지금 것과 같다


def test_예시_그림에도_내_옷이_그려진다(me: TestClient) -> None:
    agree(me, "photo")
    url = start(me)
    put_on(me, url)
    image = me.get(me.get(url).json()["image"]["url"])
    assert b"data:image/jpeg;base64," in image.content


def test_고정한_칸에는_넣을_수_없고_칸_바꾸기로는_내_옷을_넣지_못한다(
    me: TestClient,
) -> None:
    agree(me, "photo")
    url = start(me)
    mine = register(me)
    assert swap(me, url, mine["id"]).status_code == 404
    me.put(f"{url}/locks", json={"slots": ["bottom"]})
    assert wear(me, url, mine["id"]).status_code == 409


@pytest.mark.parametrize("slot", ["hair", "lip", "hat", "skincare", ""])
def test_옷이_아닌_종류는_등록할_수_없다(me: TestClient, slot: str) -> None:
    agree(me, "photo")
    response = me.post(
        "/api/me/clothes", params={"slot": slot}, content=picture("JPEG")
    )
    assert response.status_code == 422


def test_동의해야_받고_형식과_크기의_제한이_내_사진과_같다(
    me: TestClient, session: Session
) -> None:
    def codes(data: bytes) -> set[int]:
        new = me.post("/api/me/clothes", params={"slot": "top"}, content=data)
        mine = me.put("/api/me/photo", content=data)
        return {read(me, data).status_code, new.status_code, mine.status_code}

    assert codes(picture()) == {403}
    agree(me, "body")  # 신체 정보 동의로는 안 된다
    assert codes(picture()) == {403}
    agree(me, "photo")
    for data, status in (
        (b"", 415),
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", 415),
        (picture("GIF"), 415),
        (picture()[:100], 415),
        (b"x" * (storage.MAX_UPLOAD + 1), 413),
    ):
        assert codes(data) == {status}
    assert count(session, Clothing) == 0


def test_사진은_암호화하고_부가_정보와_로그를_남기지_않는다(
    me: TestClient, session: Session, key: str, caplog: pytest.LogCaptureFixture
) -> None:
    agree(me, "photo")
    raw = picture(gps=True)
    caplog.set_level(logging.INFO)
    assert b"secret-camera" in raw
    read(me, raw)
    mine = me.post("/api/me/clothes", params={"slot": "top"}, content=raw).json()

    stored = session.scalars(select(Clothing.data)).one()
    assert b"JFIF" not in stored  # 그대로는 그림이 아니다
    plain = Fernet(key).decrypt(stored)
    assert b"secret-camera" not in plain
    with Image.open(BytesIO(plain)) as image:
        assert not image.getexif()
    response = me.get(mine["photo_url"])
    assert response.content == plain
    assert "no-store" in response.headers["cache-control"]
    assert caplog.text  # 요청은 남는다
    assert "secret-camera" not in caplog.text and "JFIF" not in caplog.text


def test_키가_없으면_평문으로_두지_않고_실패한다(
    me: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    agree(me, "photo")
    monkeypatch.delenv("PHOTO_KEY")
    monkeypatch.delenv("PHOTO_KEY_FILE", raising=False)
    with pytest.raises(RuntimeError, match="PHOTO_KEY"):
        register(me)
    assert count(session, Clothing) == 0


def test_가상_얼굴이어도_내_옷을_입힌_결과는_암호화한다(
    me: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    edits(monkeypatch, drawn)
    agree(me, "photo")
    url = start(me)
    put_on(me, url)
    job = me.get(url).json()["image"]["url"].split("/")[-1]
    stored = session.scalars(
        select(TryonJob.image).where(TryonJob.id == UUID(job))
    ).one()
    assert stored and b"result:" not in stored


def test_남의_옷과_사진은_보거나_입거나_지울_수_없다(
    me: TestClient, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    edits(monkeypatch, drawn)
    agree(me, "photo")
    url = start(me)
    mine = put_on(me, url)
    shown = me.get(url).json()["image"]["url"]
    other = member("b@example.com")
    agree(other, "photo")
    others = start(other)

    for browser, code in ((other, 404), (client, 401)):
        assert browser.get(mine["photo_url"]).status_code == code
        assert browser.get(shown).status_code == code
        assert wear(browser, others, mine["id"]).status_code == code
        assert wear(browser, url, mine["id"]).status_code == code
    assert other.get("/api/me/clothes").json() == []
    assert client.get("/api/me/clothes").status_code == 401
    assert read(client, shot(BLUE)).status_code == 401
    # 남의 입어 보기에 내 옷을 넣을 수도 없다
    assert wear(other, url, register(other)["id"]).status_code == 404

    # 남이 지우기를 눌러도 내 것은 그대로다
    assert other.delete(f"/api/me/clothes/{mine['id']}").status_code == 204
    assert client.delete(f"/api/me/clothes/{mine['id']}").status_code == 401
    assert me.get(mine["photo_url"]).status_code == 200
    assert me.get(shown).status_code == 200


def test_지우면_그_옷을_입힌_결과가_모든_입어_보기에서_지워지고_나머지는_남는다(
    me: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    edits(monkeypatch, drawn)
    agree(me, "photo")
    first, second = start(me), start(me)
    plain = me.get(first).json()["image"]["url"]  # 내 옷이 없는 결과
    mine = put_on(me, first)
    spare = register(me, "shoes")
    lip = swap(me, first, LIP, "lip").json()["candidate"]["image"]
    assert lip is None
    wear(me, second, mine["id"])
    work()
    now, later = me.get(first).json(), me.get(second).json()
    urls = [
        now["image"]["url"],
        now["candidate"]["image"]["url"],  # 다른 칸을 바꿨지만 내 옷도 입고 있다
        later["candidate"]["image"]["url"],
    ]
    assert [me.get(url).status_code for url in urls] == [200] * 3

    assert me.delete(f"/api/me/clothes/{mine['id']}").status_code == 204

    assert me.get("/api/me/clothes").json() == [spare]
    assert me.get(mine["photo_url"]).status_code == 404
    assert [me.get(url).status_code for url in urls] == [404] * 3
    assert me.get(plain).status_code == 200
    left = me.get(first).json()
    assert (in_slots(left), left["image"], left["candidate"]) == ({}, None, None)
    assert worn(left) == {"top": str(TOP), "bottom": None, "hair": None, "lip": None}
    assert me.get(second).json()["candidate"] is None
    # 빈 칸으로 다시 그리고 이어서 바꿀 수 있다
    me.put(f"{first}/person", json={"person": "face_round"})
    work()
    assert me.get(first).json()["image"]
    assert swap(me, first, SKIRT).status_code == 202


def test_만드는_동안_지우면_늦게_끝나도_결과가_남지_않는다(
    me: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    agree(me, "photo")
    url = start(me)
    mine = register(me)

    def removed_while_editing(look: Look) -> bytes:
        me.delete(f"/api/me/clothes/{mine['id']}")
        return drawn(look)

    edits(monkeypatch, removed_while_editing)
    job = wear(me, url, mine["id"]).json()["candidate"]["job_id"]
    work()
    session.rollback()
    assert session.get(TryonJob, UUID(job)) is None
    assert me.get(url).json()["candidate"] is None


def test_30일이_지난_내_옷과_결과는_내_사진과_함께_지워진다(
    me: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    edits(monkeypatch, drawn)
    with_photo(me)
    url = start(me)
    mine = put_on(me, url)
    shown = me.get(url).json()["image"]["url"]

    def age(share: float) -> None:
        session.rollback()
        past = func.now() - storage.LIFETIME * share
        session.execute(update(Clothing).values(created_at=past))
        session.commit()

    age(0.99)
    assert cleanup.run() == 0
    assert me.get(mine["photo_url"]).status_code == 200

    age(1)
    # 지우기 전에도 안 보이고 넣을 수 없다
    assert me.get(mine["photo_url"]).status_code == 404
    assert me.get("/api/me/clothes").json() == []
    assert in_slots(me.get(url).json()) == {}
    assert wear(me, url, mine["id"]).status_code == 404
    assert cleanup.run() == 1
    assert count(session, Clothing) == 0
    assert me.get(shown).status_code == 404
    assert me.get("/api/me/photo").status_code == 200  # 아직 30일이 안 됐다


def test_결제할_때_내_옷은_빠진다(
    me: TestClient, session: Session, bank: FakeToss
) -> None:
    session.execute(
        update(Product).where(Product.id == TOP).values(kind=ProductKind.VIRTUAL_SELLER)
    )
    session.commit()
    agree(me, "photo")
    url = start(me)
    assert me.get(url).json()["total"] == 20_000
    mine = put_on(me, url)

    tryon = me.get(url).json()
    assert (tryon["total"], tryon["available_total"]) == (10_000, 10_000)
    assert add(me, url, TOP, UUID(mine["id"])).status_code == 409
    assert held(add(me, url, TOP)) == {(str(TOP), "M", 1)}

    payment = pay(me).json()
    assert payment["amount"] == 10_000
    paid = confirm(me, payment, bank.pay(payment))
    assert paid.status_code == 200, paid.text
    orders = me.get("/api/me/orders").json()
    assert [line["product_id"] for o in orders for line in o["lines"]] == [str(TOP)]
    assert [o["total"] for o in orders] == [10_000]


def test_내_옷만_있으면_담을_것이_없다(me: TestClient) -> None:
    agree(me, "photo")
    url = start(me)
    put_on(me, url)
    put_on(me, url, "top")
    assert me.get(url).json()["total"] == 0
    assert add(me, url).status_code == 409
    assert held(me.get("/api/me/cart")) == set()


def test_내_옷은_상품_목록과_랭킹과_추천과_검색과_코디_조합에_나오지_않는다(
    me: TestClient, session: Session
) -> None:
    agree(me, "photo")
    url = start(me)
    mine = put_on(me, url)["id"]
    # 내 옷을 남긴 채 다른 칸을 바꾸고, 내 옷을 다시 상품으로 바꾼다
    for value, slot in ((LIP, "lip"), (PANTS, "bottom")):
        job = swap(me, url, value, slot).json()["candidate"]["job_id"]
        work()
        decide(me, url, job, "keep")
    assert [kind for kind, _ in actions(session)] == ["swap"] * 3
    add(me, url, TOP, PANTS, LIP)  # 랭킹에 오를 상품
    ranking.rebuild(session)
    home.rebuild(session)

    for path in ("/products", "/products?ranked=true", "/home", "/outfits"):
        response = me.get(f"/api{path}")
        assert response.status_code == 200, path
        assert str(TOP) in response.text, path
        assert mine not in response.text, path
    assert me.get(f"/api/products/{mine}").status_code == 404
    session.rollback()
    assert mine not in index.documents(session)
    looks = me.post("/api/outfits/compose", json={})
    assert looks.status_code == 200 and looks.json()
    assert mine not in looks.text
    pinned = me.post("/api/outfits/compose", json={"pinned": [mine]})
    assert pinned.status_code == 409
    # 취향으로도 배우지 않는다. 립은 내 옷이 아니라서 그대로 배운다
    assert mine not in me.get("/api/me/memory").text


def test_내_옷은_취향으로_배우지_않는다(me: TestClient, session: Session) -> None:
    for product_id, color in (
        (PANTS, ColorName.NAVY),
        (SKIRT, ColorName.NAVY),
        (SHORTS, ColorName.RED),
    ):
        colored = Attributes(category=Category.BOTTOM, color=lab(color))
        session.execute(
            update(Product).where(Product.id == product_id).values(attributes=colored)
        )
    session.commit()
    agree(me, "photo")
    url = start(me)

    def to(product_id: UUID) -> None:
        job = swap(me, url, product_id).json()["candidate"]["job_id"]
        work()
        decide(me, url, job, "keep")

    put_on(me, url)  # 남색 바지 → 내 옷
    to(SKIRT)  # 내 옷 → 남색 치마
    assert me.get("/api/me/memory").json()["remembered"] == []
    to(SHORTS)  # 상품끼리 바꾼 것은 배운다
    assert len(me.get("/api/me/memory").json()["remembered"]) == 1


def test_회원을_지우면_내_옷도_지워진다(me: TestClient, session: Session) -> None:
    agree(me, "photo")
    register(me)
    user = session.scalars(select(User)).one()
    session.delete(user)
    session.commit()
    assert count(session, Clothing) == 0
