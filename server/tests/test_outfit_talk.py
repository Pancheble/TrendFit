"""대화로 코디 고치기: 고정, 되묻기, 저장, 행동 기록. 말 알아듣기는 test_outfit_listen.py."""

from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_cart import lines, member
from test_compose import put
from test_tryon import actions, worn

from app.catalog.models import Product, ProductSize
from app.contract import ColorName, ProductKind
from app.outfit.models import Outfit, OutfitItem
from app.reco import preference
from app.reco.models import SlotPreference

OUTFIT, JACKET, SHIRT, JEANS, SHOE = (UUID(int=i) for i in range(1, 6))
SKIRT, WHITE_SKIRT, SLACKS, SHOE2 = (UUID(int=i) for i in range(11, 15))
BASE = [JACKET, SHIRT, JEANS, SHOE]


@pytest.fixture
def closet(session: Session) -> Session:
    """재킷, 셔츠, 청바지, 신발로 된 코디와 바꿀 상품."""
    put(session, "outer", id=JACKET, name="울 블랙 싱글 재킷", price=100_000)
    put(session, "top", id=SHIRT, name="코튼 화이트 셔츠", price=30_000)
    put(session, "bottom", id=JEANS, name="데님 블루 청바지", price=40_000)
    put(session, "shoes", id=SHOE, name="레더 블랙 로퍼", price=50_000)
    put(session, "bottom", id=SKIRT, name="울 블랙 롱 스커트", price=45_000)
    put(
        session,
        "bottom",
        ColorName.WHITE,
        id=WHITE_SKIRT,
        name="코튼 화이트 미니 스커트",
        price=60_000,
    )
    put(session, "bottom", id=SLACKS, name="울 블랙 슬랙스", price=20_000)
    put(session, "shoes", id=SHOE2, name="나일론 블랙 스니커즈", price=55_000)
    items = [OutfitItem(position=i, product_id=p) for i, p in enumerate(BASE)]
    session.add(Outfit(id=OUTFIT, name="출근 코디", position=0, items=items))
    session.commit()
    return session


def ids(products: list[dict[str, Any]]) -> list[UUID]:
    return [UUID(p["id"]) for p in products]


def talk(
    browser: TestClient, said: str = "", items: list[UUID] = BASE, **body: Any
) -> dict[str, Any]:
    body = {k: [str(i) for i in v] if k == "pinned" else v for k, v in body.items()}
    answer = browser.post(
        f"/api/outfits/{OUTFIT}/talk",
        json={"said": said, "items": [str(i) for i in items], **body},
    )
    assert answer.status_code == 200, answer.text
    found: dict[str, Any] = answer.json()
    return found


def choose(
    browser: TestClient, asked: dict[str, Any], label: str, **body: Any
) -> dict[str, Any]:
    """되물은 것 가운데 하나를 고른다."""
    [option] = [o for o in asked["options"] if o["label"] == label]
    return talk(
        browser,
        items=ids(asked["items"]),
        **{k: option[k] for k in ("wants", "pinned", "budget")},
        **body,
    )


def edits(browser: TestClient, items: list[UUID], new: UUID | None = None) -> Any:
    return browser.post(
        f"/api/outfits/{OUTFIT}/edits",
        json={"id": str(new or uuid4()), "items": [str(i) for i in items]},
    )


# ---------- 바꾸기와 고정 ----------
def test_말한_칸만_바뀌고_고정한_상품은_그대로다(
    client: TestClient, closet: Session
) -> None:
    found = talk(client, "재킷은 그대로, 청바지 대신 치마로")

    now = ids(found["items"])
    assert now[2] in (SKIRT, WHITE_SKIRT)
    assert [now[0], now[1], now[3]] == [JACKET, SHIRT, SHOE]
    assert found["pinned"] == [str(JACKET)]
    [changed] = found["changed"]
    assert (changed["before"]["id"], changed["after"]) == (str(JEANS), str(now[2]))
    assert found["total"] == sum(p["price"] for p in found["items"])
    assert found["options"] == []
    assert found["reply"] == "고정했어요: 아우터. 바꿨어요: 하의."


def test_고정한_칸을_바꾸라고_하면_묻고_풀어야_바꾼다(
    client: TestClient, closet: Session
) -> None:
    asked = talk(client, "치마로 바꾸고 신발도 바꿔 줘", pinned=[JEANS, JACKET])

    # 고정하지 않은 신발까지, 한 말의 어느 것도 바꾸지 않는다
    assert (ids(asked["items"]), asked["changed"]) == (BASE, [])
    assert asked["pinned"] == [str(JACKET), str(JEANS)]
    assert "고정한 칸이라 바꾸지 않았어요: 하의" in asked["reply"]

    found = choose(client, asked, "고정 풀고 바꾸기")
    now = ids(found["items"])
    assert now[:2] == [JACKET, SHIRT]
    assert now[2] in (SKIRT, WHITE_SKIRT)
    assert now[3] == SHOE2
    assert found["pinned"] == [str(JACKET)]


def test_다_바꾸라고_해도_고정한_상품은_남는다(
    client: TestClient, closet: Session
) -> None:
    for part in ("outer", "top"):
        put(closet, part, name=f"다른 {part}")

    now = ids(talk(client, "다 바꿔 줘", pinned=[SHIRT])["items"])
    assert now[1] == SHIRT
    assert not {now[0], now[2], now[3]} & set(BASE)

    now = ids(talk(client, "재킷 말고 다 바꿔 줘")["items"])
    assert now[0] == JACKET
    assert not set(now[1:]) & set(BASE)

    refused = talk(client, "다 바꿔 줘", pinned=BASE)
    assert ids(refused["items"]) == BASE
    assert "모두 고정" in refused["reply"]


def test_고정하고_풀기만_하면_상품은_그대로다(
    client: TestClient, closet: Session
) -> None:
    found = talk(client, "신발 빼고 다 그대로")
    assert (ids(found["items"]), found["pinned"]) == (
        BASE,
        [str(p) for p in (JACKET, SHIRT, JEANS)],
    )
    found = talk(client, "재킷 고정 풀어 줘", pinned=[JACKET, SHOE])
    assert (ids(found["items"]), found["pinned"]) == (BASE, [str(SHOE)])
    found = talk(client, "다 고정 풀어 줘", pinned=BASE)
    assert (ids(found["items"]), found["pinned"]) == (BASE, [])


@pytest.mark.parametrize(
    "said",
    ["청바지는 안 바꾸면 안 돼", "치마로 바꾸지 마", "치마는 싫어", "치마 말고", ""],
)
def test_알아듣지_못하면_상품도_고정도_예산도_그대로다(
    client: TestClient, closet: Session, said: str
) -> None:
    found = talk(client, said, pinned=[SHOE], budget=500_000)

    assert (ids(found["items"]), found["changed"]) == (BASE, [])
    assert (found["pinned"], found["budget"]) == ([str(SHOE)], 500_000)
    assert found["reply"].startswith("알아듣지 못해서 바꾸지 않았어요")
    assert said in found["reply"]


def test_없는_칸이나_지금과_다른_것을_말하면_바꾸지_않고_알린다(
    client: TestClient, closet: Session
) -> None:
    found = talk(client, "립은 다른 걸로 바꿔 줘")
    assert ids(found["items"]) == BASE
    assert "이 코디에 없는 칸이라 바꾸지 않았어요: 립" in found["reply"]

    # 청바지를 입었는데 "치마 바꿔 줘"는 치마로 바꾸라는 말일 수도 있다
    found = talk(client, "치마 바꿔 줘")
    assert ids(found["items"]) == BASE
    assert "'치마로 바꿔 줘'" in found["reply"]
    assert ids(talk(client, "청바지 바꿔 줘")["items"])[2] != JEANS

    # 이미 치마를 입었는데 "청바지 대신 치마로"라고 하면 다른 치마로 바꾸지 않는다
    wearing = [JACKET, SHIRT, SKIRT, SHOE]
    found = talk(client, "청바지 대신 치마로", items=wearing)
    assert ids(found["items"]) == wearing
    assert "'다른 치마로 바꿔 줘'" in found["reply"]
    found = talk(client, "다른 치마로 바꿔 줘", items=wearing)
    assert ids(found["items"])[2] == WHITE_SKIRT
    # 슬랙스를 청바지라고 불러도 치마를 달라는 뜻은 분명하다
    found = talk(client, "청바지 대신 치마로", items=[JACKET, SHIRT, SLACKS, SHOE])
    assert ids(found["items"])[2] in (SKIRT, WHITE_SKIRT)


def test_본_상품은_되도록_다시_나오지_않는다(
    client: TestClient, closet: Session
) -> None:
    now, seen = BASE, []
    for _ in range(3):  # 하의가 셋 더 있다
        seen.append(str(now[2]))
        now = ids(talk(client, "하의 바꿔 줘", items=now, seen=seen)["items"])
    assert {*seen, str(now[2])} == {str(i) for i in (JEANS, SKIRT, WHITE_SKIRT, SLACKS)}


def test_빼_달라고_한_종류는_나오지_않는다(client: TestClient, closet: Session) -> None:
    now = [JACKET, SHIRT, SKIRT, SHOE]
    seen: list[str] = []
    for _ in range(3):
        found = talk(client, "치마 말고 다른 걸로", items=now, seen=seen)
        seen.append(str(ids(found["items"])[2]))
    assert set(seen) == {str(JEANS), str(SLACKS)}


# ---------- 조건을 풀지 묻기 ----------
def test_맞는_상품이_없으면_어느_조건을_풀지_묻는다(
    client: TestClient, closet: Session
) -> None:
    asked = talk(client, "재킷은 그대로, 빨간 치마로 바꿔 줘")

    assert (ids(asked["items"]), asked["changed"]) == (BASE, [])
    assert "맞는 상품이 없어서 바꾸지 않았어요: 빨간색 치마" in asked["reply"]
    # 빨간 하의는 하나도 없다. 풀어도 소용없는 것은 묻지 않는다
    assert [o["label"] for o in asked["options"]] == [
        "색은 아무거나 괜찮아요",
        "하의 종류와 색 모두 괜찮아요",
    ]
    found = choose(client, asked, "색은 아무거나 괜찮아요")
    assert ids(found["items"])[2] in (SKIRT, WHITE_SKIRT)
    assert found["pinned"] == [str(JACKET)]


def test_품절과_가격_없는_상품과_합성_상품으로는_바꾸지_않는다(
    client: TestClient, closet: Session
) -> None:
    put(closet, "shoes", name="부츠 1", stock=0)
    put(closet, "shoes", name="부츠 2", price=None, kind=ProductKind.REAL)
    put(closet, "shoes", name="부츠 3", kind=ProductKind.SYNTHETIC)

    asked = talk(client, "부츠로 바꿔 줘")
    assert ids(asked["items"]) == BASE
    assert [o["label"] for o in asked["options"]] == ["신발이면 다 괜찮아요"]
    assert ids(choose(client, asked, "신발이면 다 괜찮아요")["items"])[3] == SHOE2

    # 풀 조건도 없으면 묻지 않는다
    closet.execute(update(ProductSize).values(stock=0))
    closet.commit()
    asked = talk(client, "신발 바꿔 줘")
    assert (ids(asked["items"]), asked["options"]) == (BASE, [])


def test_예산을_넘으면_바꾸지_않고_얼마면_되는지_묻는다(
    client: TestClient, closet: Session
) -> None:
    # 재킷, 셔츠, 신발이 180,000원이고 가장 싼 치마가 45,000원이다
    found = talk(client, "치마로 바꿔 줘", budget=225_000)
    assert ids(found["items"])[2] == SKIRT
    assert found["total"] == 225_000

    asked = talk(client, "치마로 바꿔 줘", budget=224_999)
    assert (ids(asked["items"]), asked["budget"]) == (BASE, 224_999)
    assert [o["label"] for o in asked["options"]] == [
        "225,000원까지 늘리기",
        "예산 풀기",
    ]
    found = choose(client, asked, "225,000원까지 늘리기")
    assert (ids(found["items"])[2], found["budget"]) == (SKIRT, 225_000)
    assert choose(client, asked, "예산 풀기")["budget"] is None


def test_가격_없는_상품이_있으면_예산에_맞출_수_없다고_묻는다(
    client: TestClient, closet: Session
) -> None:
    shoe = closet.get_one(Product, SHOE)
    shoe.price, shoe.kind = None, ProductKind.REAL
    closet.commit()

    asked = talk(client, "치마로", budget=1_000_000)
    assert ids(asked["items"]) == BASE
    assert "가격 정보가 없는 상품(신발)" in asked["reply"]
    found = choose(client, asked, "예산 풀기")
    assert ids(found["items"])[3] == SHOE
    assert found["changed"]
    assert found["total"] == sum(p["price"] or 0 for p in found["items"])


# ---------- 저장, 입어 보기, 담기 ----------
def test_저장하면_새_코디가_생기고_입어_보고_한_번에_담는다(closet: Session) -> None:
    me = member("a@example.com")
    now = ids(talk(me, "치마로")["items"])

    saved = edits(me, now)
    assert saved.status_code == 201
    mine = saved.json()
    assert (ids(mine["items"]), mine["name"]) == (now, "출근 코디 (고친 코디)")
    assert [o["id"] for o in me.get("/api/me/outfits").json()] == [mine["id"]]
    # 원래 코디는 그대로다
    assert ids(me.get(f"/api/outfits/{OUTFIT}").json()["items"]) == BASE

    # 옷 사진이 있어야 입어 볼 수 있다
    drawn = "/api/product-images/pants-navy-solid.png"
    closet.execute(update(Product).values(image_url=drawn))
    closet.commit()
    tryon = me.post("/api/tryons", json={"outfit_id": mine["id"]})
    assert tryon.status_code == 201
    slots = {k: v for k, v in worn(tryon.json()).items() if v}
    assert slots == dict(
        zip(("outer", "top", "bottom", "shoes"), map(str, now), strict=True)
    )
    cart = me.post(
        f"/api/outfits/{mine['id']}/cart", json={"sizes": {str(i): "M" for i in now}}
    )
    assert {line[0] for line in lines(cart.json())} == {str(i) for i in now}


def test_고친_코디는_주인에게만_보인다(client: TestClient, closet: Session) -> None:
    me, other = member("a@example.com"), member("b@example.com")
    new = uuid4()
    assert edits(client, [JACKET, SHIRT, SKIRT, SHOE]).status_code == 401
    assert edits(me, [JACKET, SHIRT, SKIRT, SHOE], new).status_code == 201

    url = f"/api/outfits/{new}"
    assert me.get(url).status_code == 200
    for stranger in (client, other):
        assert stranger.get(url).status_code == 404
        assert [o["id"] for o in stranger.get("/api/outfits").json()] == [str(OUTFIT)]
        body = {"items": [str(i) for i in BASE], "said": "치마로"}
        assert stranger.post(f"{url}/talk", json=body).status_code == 404
    assert other.put(f"/api/me/outfits/{new}").status_code == 404
    assert other.post(f"{url}/cart", json={"sizes": {}}).status_code == 404
    assert other.post("/api/tryons", json={"outfit_id": str(new)}).status_code == 404
    # 남의 번호로는 저장할 수 없다
    assert edits(other, [JACKET, SHIRT, SLACKS, SHOE], new).status_code == 409
    # 둘이 같은 코디를 고쳐도 이름이 부딪히지 않는다
    assert edits(other, [JACKET, SHIRT, SKIRT, SHOE]).status_code == 201


def test_칸이_맞지_않거나_바꾼_것이_없으면_거절한다(closet: Session) -> None:
    me = member("a@example.com")
    fake = put(closet, "bottom", kind=ProductKind.SYNTHETIC)
    assert edits(me, BASE).status_code == 409
    for items in (
        [],
        BASE[:3],
        [SHIRT, JACKET, JEANS, SHOE],
        [JACKET, SHIRT, SHOE2, SHOE],
        [JACKET, SHIRT, fake, SHOE],
        [JACKET, SHIRT, UUID(int=99), SHOE],
    ):
        assert edits(me, items).status_code == 409
        body = {"items": [str(i) for i in items], "said": "치마로"}
        assert me.post(f"/api/outfits/{OUTFIT}/talk", json=body).status_code == 409
    url = f"/api/outfits/{OUTFIT}/talk"
    body = {"items": [str(i) for i in BASE], "pinned": [str(SKIRT)]}
    assert me.post(url, json=body).status_code == 409
    wrong = {"items": body["items"], "wants": [{"part": "shoes", "kind": "skirt"}]}
    assert me.post(url, json=wrong).status_code == 422
    assert closet.scalars(select(Outfit.id)).all() == [OUTFIT]


# ---------- 행동 ----------
def test_저장할_때_바꾼_칸마다_전과_후와_남긴_칸이_남는다(closet: Session) -> None:
    me = member("a@example.com")
    now = ids(talk(me, "치마로 바꾸고 신발도 바꿔 줘")["items"])
    # 말만 하고 저장하지 않은 것은 좋아서 바꾼 것인지 알 수 없다
    assert actions(closet) == []

    new = uuid4()
    for _ in range(2):  # 같은 요청이 다시 와도 한 번만 남는다
        assert edits(me, now, new).status_code == 201

    found = actions(closet)
    assert [kind for kind, _ in found] == ["swap", "swap"]
    kept = {"outer": str(JACKET), "top": str(SHIRT)}
    assert [
        {k: v for k, v in detail.items() if k != "swap_id"} for _, detail in found
    ] == [
        {"slot": "bottom", "before": str(JEANS), "after": str(now[2]), "kept": kept},
        {"slot": "shoes", "before": str(SHOE), "after": str(SHOE2), "kept": kept},
    ]
    assert len(me.get("/api/me/outfits").json()) == 1


def test_고친_코디를_또_고치면_그때_바꾼_칸만_남는다(closet: Session) -> None:
    me = member("a@example.com")
    first, second = uuid4(), uuid4()
    edits(me, [JACKET, SHIRT, SKIRT, SHOE], first)

    again = me.post(
        f"/api/outfits/{first}/edits",
        json={
            "id": str(second),
            "items": [str(i) for i in (JACKET, SHIRT, SKIRT, SHOE2)],
        },
    )

    assert again.json()["name"] == "출근 코디 (고친 코디)"
    assert [detail["slot"] for _, detail in actions(closet)] == ["bottom", "shoes"]


def test_바꾼_칸이_취향_배치에서_고른_쪽과_버린_쪽이_된다(closet: Session) -> None:
    me = member("a@example.com")
    edits(me, [JACKET, SHIRT, WHITE_SKIRT, SHOE])

    preference.rebuild(closet)

    tastes = {
        (row.slot, row.value): row.score
        for row in closet.scalars(select(SlotPreference))
    }
    assert tastes[("bottom", "white")] > 0 > tastes[("bottom", "black")]
    assert {slot for slot, _ in tastes} == {"bottom"}


def test_가격을_모르는_쇼핑몰_상품으로_바꾸고_예산이_있으면_묻는다(
    client: TestClient, closet: Session
) -> None:
    boots = put(
        closet, "shoes", name="부츠", price=None, stock=0, kind=ProductKind.REAL,
        source="ably",
    )  # fmt: skip
    assert ids(talk(client, "부츠로 바꿔 줘")["items"])[3] == boots

    asked = talk(client, "부츠로 바꿔 줘", budget=1_000_000)
    assert ids(asked["items"]) == BASE
    assert [o["label"] for o in asked["options"]] == ["예산 풀기"]
