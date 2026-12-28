"""입어 보기. 작업을 넣고 워커를 돌린 뒤 API로 결과를 본다."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from test_cart import lines, member
from test_products import product

from app.catalog.models import Product, ProductSize
from app.contract import Attributes, Category, ProductKind
from app.main import app
from app.outfit.models import Outfit, OutfitItem
from app.reco.log import Slot
from app.reco.models import Action
from app.tryon import editor, worker
from app.tryon.editor import Edited, Look
from app.tryon.models import TryonJob

OUTFIT, TOP, PANTS, SKIRT, SHORTS, LIP, FAKE = (UUID(int=i) for i in range(1, 8))


@pytest.fixture
def me(session: Session) -> TestClient:
    rows = {
        TOP: Category.TOP,
        PANTS: Category.BOTTOM,
        SKIRT: Category.BOTTOM,
        SHORTS: Category.BOTTOM,
        LIP: Category.LIP,
    }
    products: dict[UUID, Product] = {
        i: product(
            id=i,
            name=str(i.int),
            price=10_000,
            image_url="/api/product-images/pants-navy-solid.png",
            attributes=Attributes(category=c),
            sizes=[ProductSize(size="M", position=0, stock=5)],
        )
        for i, c in rows.items()
    }
    items = [
        OutfitItem(position=i, product=products[p]) for i, p in enumerate((TOP, PANTS))
    ]
    session.add_all(products.values())
    session.add(
        product(
            id=FAKE,
            kind=ProductKind.SYNTHETIC,
            attributes=Attributes(category=Category.BOTTOM),
        )
    )
    session.add(Outfit(id=OUTFIT, name="시험 코디", position=0, items=items))
    session.commit()
    return member("a@example.com")


def work() -> None:
    while worker.run_once():
        pass


def start(browser: TestClient) -> str:
    response = browser.post("/api/tryons", json={"outfit_id": str(OUTFIT)})
    assert response.status_code == 201
    work()
    return f"/api/tryons/{response.json()['id']}"


def swap(
    browser: TestClient,
    url: str,
    value: UUID | str,
    slot: str = "bottom",
    job_id: UUID | None = None,
) -> Any:
    body = {"job_id": str(job_id or uuid4()), "slot": slot, "value": str(value)}
    return browser.post(f"{url}/swaps", json=body)


def decide(browser: TestClient, url: str, job_id: str, choice: str) -> Any:
    return browser.post(f"{url}/swaps/{job_id}/decision", json={"choice": choice})


def worn(tryon: dict[str, Any]) -> dict[str, str | None]:
    return {
        s["slot"]: s["product"]["id"] if s["product"] else s["hair"]
        for s in tryon["slots"]
    }


def actions(session: Session) -> list[tuple[str, dict[str, Any]]]:
    session.rollback()
    rows = session.scalars(select(Action).order_by(Action.id))
    return [(a.kind, a.detail) for a in rows]


def edits(monkeypatch: pytest.MonkeyPatch, fake: Callable[[Look], bytes]) -> None:
    """이미지 만드는 곳만 바꿔 끼운다."""
    monkeypatch.setattr(
        editor, "edit", lambda look: Edited(fake(look), "image/png", sample=False)
    )


def test_코디의_옷이_칸에_들어가고_예시라고_나온다(me: TestClient) -> None:
    created = me.post("/api/tryons", json={"outfit_id": str(OUTFIT)}).json()
    expected = {"top": str(TOP), "bottom": str(PANTS), "hair": None, "lip": None}
    assert worn(created) == expected  # 이미지를 기다리지 않는다
    assert (created["image"], created["image_pending"]) == (None, True)

    work()

    opened = me.get(f"/api/tryons/{created['id']}").json()
    assert worn(opened) == expected
    assert opened["image"]["sample"] is True
    assert opened["image_pending"] is False
    image = me.get(opened["image"]["url"])
    assert image.headers["content-type"].startswith("image/svg+xml")
    assert "private" in image.headers["cache-control"]


def test_한_칸만_바뀌고_남기면_전과_후와_남은_칸이_기록된다(
    me: TestClient, session: Session
) -> None:
    url = start(me)
    before = me.get(url).json()

    response = swap(me, url, SKIRT)
    assert response.status_code == 202  # 작업 번호를 바로 받는다
    candidate = response.json()["candidate"]
    assert (candidate["status"], candidate["image"]) == ("queued", None)
    assert worn(response.json()) == worn(before)
    assert decide(me, url, candidate["job_id"], "keep").status_code == 409

    work()
    assert me.get(url).json()["candidate"]["status"] == "done"
    assert actions(session) == []  # 보기만 한 것은 남기지 않는다

    for _ in range(2):  # 두 번 보내도 한 번만 남는다
        kept = decide(me, url, candidate["job_id"], "keep").json()
    assert worn(kept) == worn(before) | {"bottom": str(SKIRT)}
    assert kept["candidate"] is None
    assert kept["image"]["url"].endswith(candidate["job_id"])
    assert actions(session) == [
        (
            "swap",
            {
                "swap_id": candidate["job_id"],
                "slot": "bottom",
                "before": str(PANTS),
                "after": str(SKIRT),
                "kept": {"top": str(TOP)},
            },
        )
    ]
    assert decide(me, url, candidate["job_id"], "awkward").status_code == 409


def test_고를_때까지_걸린_시간은_고른_뒤에_행동에_남는다(
    me: TestClient, session: Session
) -> None:
    url = start(me)
    body = {"job_id": str(uuid4()), "slot": "bottom", "value": str(SKIRT)}
    assert me.post(f"{url}/swaps", json={**body, "elapsed_ms": -1}).status_code == 422
    assert (
        me.post(f"{url}/swaps", json={**body, "elapsed_ms": 4_200}).status_code == 202
    )
    work()
    decide(me, url, body["job_id"], "keep")

    assert actions(session)[0][1]["elapsed_ms"] == 4_200


def test_이번만과_어색해요(me: TestClient, session: Session) -> None:
    url = start(me)
    hair = swap(me, url, "bob", "hair").json()["candidate"]["job_id"]
    work()
    once = decide(me, url, hair, "only_this_time").json()
    assert worn(once)["hair"] == "bob"

    lip = swap(me, url, LIP, "lip").json()["candidate"]["job_id"]
    work()
    reverted = decide(me, url, lip, "awkward").json()
    assert (worn(reverted), reverted["image"]) == (worn(once), once["image"])
    assert reverted["candidate"] is None

    saved = actions(session)
    assert [kind for kind, _ in saved] == [
        "swap",
        "only_this_time",
        "swap",
        "awkward_revert",
    ]
    assert saved[1][1] == {"swap_id": hair}
    assert saved[3][1] == {"swap_id": lip}
    assert saved[2][1]["before"] is None
    assert saved[2][1]["kept"] == {"top": str(TOP), "bottom": str(PANTS), "hair": "bob"}


def test_고정한_칸은_서버에서도_바뀌지_않는다(me: TestClient) -> None:
    url = start(me)
    pending = swap(me, url, SKIRT).json()["candidate"]["job_id"]
    work()

    # 바꿔 보던 칸을 고정하면 바꾼 뒤를 버린다
    locked = me.put(f"{url}/locks", json={"slots": ["bottom"]}).json()
    assert [s["slot"] for s in locked["slots"] if s["locked"]] == ["bottom"]
    assert locked["candidate"] is None
    assert decide(me, url, pending, "keep").status_code == 409
    assert swap(me, url, SKIRT).status_code == 409

    # 다른 칸을 바꿔도 그대로다
    job = swap(me, url, LIP, "lip").json()["candidate"]["job_id"]
    work()
    kept = decide(me, url, job, "keep").json()
    assert worn(kept)["bottom"] == str(PANTS)

    me.put(f"{url}/locks", json={"slots": []})
    assert swap(me, url, SKIRT).status_code == 202


def test_한_번에_한_칸만_맞는_값으로_바꾼다(me: TestClient) -> None:
    url = start(me)
    two = {"job_id": str(uuid4()), "slot": "bottom", "value": str(SKIRT)}
    assert me.post(f"{url}/swaps", json={**two, "slots": {}}).status_code == 422
    assert swap(me, url, TOP, "top").status_code == 422  # MVP에서 못 바꾸는 칸
    assert swap(me, url, PANTS).status_code == 409  # 지금 것과 같다
    for value, slot in (
        (LIP, "bottom"),
        (FAKE, "bottom"),
        (uuid4(), "bottom"),
        ("bob", "bottom"),
        ("mohawk", "hair"),
    ):
        assert swap(me, url, value, slot).status_code == 404
    assert me.get(url).json()["candidate"] is None


def test_늦게_끝난_예전_작업이_지금_화면을_덮지_않는다(
    me: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = start(me)
    first = swap(me, url, SKIRT).json()["candidate"]["job_id"]
    second = uuid4()

    def slow(look: Look) -> bytes:
        bottom = look.products[Slot.BOTTOM].id
        if bottom == SKIRT:  # 첫 작업을 만드는 동안 다음 작업이 들어와 먼저 끝난다
            assert swap(me, url, SHORTS, job_id=second).status_code == 202
            worker.process(second)
        return str(bottom).encode()

    edits(monkeypatch, slow)
    work()

    shown = me.get(url).json()
    assert shown["candidate"]["job_id"] == str(second)
    assert me.get(shown["candidate"]["image"]["url"]).content == str(SHORTS).encode()
    assert decide(me, url, first, "keep").status_code == 409
    assert worn(shown)["bottom"] == str(PANTS)


def test_처음_이미지가_늦게_끝나도_남긴_모습을_덮지_않는다(
    me: TestClient, session: Session
) -> None:
    created = me.post("/api/tryons", json={"outfit_id": str(OUTFIT)}).json()
    url = f"/api/tryons/{created['id']}"
    job = swap(me, url, SKIRT).json()["candidate"]["job_id"]
    worker.process(UUID(job))
    kept = decide(me, url, job, "keep").json()

    work()

    assert me.get(url).json()["image"] == kept["image"]


def test_시작하기_전에_다른_것으로_바꾸면_예전_것은_만들지_않는다(
    me: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = start(me)
    made: list[UUID] = []

    def note(look: Look) -> bytes:
        made.append(look.products[Slot.BOTTOM].id)
        return b"x"

    edits(monkeypatch, note)
    swap(me, url, SKIRT)
    swap(me, url, SHORTS)
    work()
    assert made == [SHORTS]


def test_실패하면_전_이미지가_남고_세_번만_시도한다(
    me: TestClient, monkeypatch: pytest.MonkeyPatch, session: Session
) -> None:
    url = start(me)
    before = me.get(url).json()
    tries: list[int] = []

    def broken(look: Look) -> bytes:
        tries.append(1)
        raise RuntimeError("시험용 실패")

    edits(monkeypatch, broken)
    job = swap(me, url, SKIRT).json()["candidate"]["job_id"]
    work()

    assert len(tries) == worker.MAX_ATTEMPTS == 3
    after = me.get(url).json()
    assert after["candidate"]["status"] == "failed"
    assert (after["image"], worn(after)) == (before["image"], worn(before))
    assert me.get(after["image"]["url"]).status_code == 200
    assert decide(me, url, job, "keep").status_code == 409
    assert actions(session) == []

    # 다시 골라 새 작업으로 해 볼 수 있다
    edits(monkeypatch, lambda look: b"ok")
    swap(me, url, SKIRT)
    work()
    assert me.get(url).json()["candidate"]["status"] == "done"


def test_한_번_실패해도_다시_시도해서_된다(
    me: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = start(me)
    tries: list[int] = []

    def flaky(look: Look) -> bytes:
        tries.append(1)
        if len(tries) == 1:
            raise RuntimeError("시험용 실패")
        return b"ok"

    edits(monkeypatch, flaky)
    swap(me, url, SKIRT)
    work()
    assert len(tries) == 2
    assert me.get(url).json()["candidate"]["status"] == "done"


def test_같은_작업이_두_번_와도_한_번만_처리한다(
    me: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = start(me)
    job_id = uuid4()
    made: list[int] = []

    def again(look: Look) -> bytes:
        made.append(1)
        worker.process(job_id)  # 처리하는 동안 같은 작업이 또 전달된다
        return b"ok"

    edits(monkeypatch, again)
    for _ in range(2):  # 화면이 같은 요청을 다시 보낸다
        assert swap(me, url, SKIRT, job_id=job_id).status_code == 202
    worker.process(job_id)
    worker.process(job_id)  # 끝난 뒤에 또 전달된다
    work()

    assert made == [1]
    assert me.get(url).json()["candidate"]["status"] == "done"
    # 같은 번호로 다른 것을 부탁하면 받지 않는다
    assert swap(me, url, SHORTS, job_id=job_id).status_code == 409


@pytest.mark.parametrize(("attempts", "status"), [(1, "done"), (3, "failed")])
def test_워커가_죽은_작업은_시간이_지나면_남은_횟수만큼_다시_한다(
    me: TestClient, session: Session, attempts: int, status: str
) -> None:
    url = start(me)
    job = swap(me, url, SKIRT).json()["candidate"]["job_id"]

    def running(until: timedelta) -> None:
        session.execute(
            update(TryonJob)
            .where(TryonJob.id == UUID(job))
            .values(
                status="running",
                attempts=attempts,
                lease_until=func.now() + until,
            )
        )
        session.commit()

    running(timedelta(minutes=1))
    work()  # 아직 누가 하고 있다
    assert me.get(url).json()["candidate"]["status"] == "running"

    running(-timedelta(minutes=1))
    work()
    assert me.get(url).json()["candidate"]["status"] == status


def test_남의_작업과_이미지를_볼_수_없다(me: TestClient, client: TestClient) -> None:
    url = start(me)
    job = swap(me, url, SKIRT).json()["candidate"]["job_id"]
    work()
    mine = me.get(url).json()
    other = member("b@example.com")
    others = start(other)

    for browser, code in ((other, 404), (client, 401)):
        assert browser.get(url).status_code == code
        assert browser.get(mine["image"]["url"]).status_code == code
        assert browser.get(mine["candidate"]["image"]["url"]).status_code == code
        assert swap(browser, url, SHORTS).status_code == code
        assert decide(browser, url, job, "keep").status_code == code
        assert browser.put(f"{url}/locks", json={"slots": []}).status_code == code
    # 내 입어 보기 주소에 남의 작업 번호를 넣어도 안 된다
    assert other.get(f"{others}/images/{job}").status_code == 404
    assert decide(other, others, job, "keep").status_code == 409
    assert me.get(url).json() == mine

    start_anonymous = client.post("/api/tryons", json={"outfit_id": str(OUTFIT)})
    assert start_anonymous.status_code == 401
    unknown = me.post("/api/tryons", json={"outfit_id": str(uuid4())})
    assert unknown.status_code == 404


def held(response: Any) -> set[tuple[str, str, int]]:
    return {(i, size, quantity) for i, size, quantity, _ in lines(response.json())}


def stock(session: Session, product_id: UUID, value: int) -> None:
    session.execute(
        update(ProductSize)
        .where(ProductSize.product_id == product_id)
        .values(stock=value)
    )
    session.commit()


def add(browser: TestClient, url: str, *ids: UUID, **extra: Any) -> Any:
    body = {"sizes": {str(i): "M" for i in ids}, **extra}
    return browser.post(f"{url}/cart", json=body)


def test_지금_칸의_상품만_담고_바꾼_뒤는_고르기_전에는_담지_않는다(
    me: TestClient, session: Session
) -> None:
    url = start(me)
    job = swap(me, url, SKIRT).json()["candidate"]["job_id"]
    work()
    opened = me.get(url).json()
    assert opened["total"] == opened["available_total"] == 20_000
    assert [s["size"] for s in opened["slots"][0]["product"]["sizes"]] == ["M"]

    assert held(add(me, url, TOP, PANTS)) == {(str(TOP), "M", 1), (str(PANTS), "M", 1)}
    assert add(me, url, TOP, SKIRT).status_code == 409  # 지금 칸에 없는 상품

    decide(me, url, job, "keep")
    swap_lip = swap(me, url, LIP, "lip").json()["candidate"]["job_id"]
    work()
    decide(me, url, swap_lip, "keep")
    # 다른 탭에서 예전 칸을 보고 담으면 아무것도 담지 않는다
    assert add(me, url, TOP, PANTS).status_code == 409
    assert add(me, url, TOP, SKIRT).status_code == 409  # 립 사이즈가 없다
    assert len(held(me.get("/api/me/cart"))) == 2

    assert len(held(add(me, url, TOP, SKIRT, LIP))) == 4
    kinds = [kind for kind, _ in actions(session) if kind.startswith("cart")]
    assert len(kinds) == 5  # 담을 때마다 상품당 한 번


def test_품절이면_먼저_묻고_담을_수_없으면_아무것도_담지_않는다(
    me: TestClient, session: Session
) -> None:
    url = start(me)
    stock(session, PANTS, 0)
    assert me.get(url).json()["available_total"] == 10_000

    assert add(me, url, TOP).status_code == 409
    assert add(me, url, TOP, PANTS, skip_sold_out=False).status_code == 409
    wrong = {"sizes": {str(TOP): "XXL"}, "skip_sold_out": True}
    assert me.post(f"{url}/cart", json=wrong).status_code == 404
    assert held(me.get("/api/me/cart")) == set()
    assert held(add(me, url, TOP, skip_sold_out=True)) == {(str(TOP), "M", 1)}

    stock(session, TOP, 0)
    assert add(me, url, skip_sold_out=True).status_code == 409


def test_남의_입어_보기는_담을_수_없다(me: TestClient) -> None:
    url = start(me)
    other = member("b@example.com")
    assert add(other, url, TOP, PANTS).status_code == 404
    assert held(other.get("/api/me/cart")) == set()
    stranger = TestClient(app, base_url="https://testserver")
    assert add(stranger, url, TOP, PANTS).status_code == 401


def test_사진_없는_상품은_입어_볼_수_없다(session: Session, me: TestClient) -> None:
    session.execute(update(Product).where(Product.id == SKIRT).values(image_url=None))
    session.commit()
    url = start(me)
    assert swap(me, url, SKIRT).status_code == 404
    assert swap(me, url, SHORTS).status_code == 202
