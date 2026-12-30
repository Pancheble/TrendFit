"""코디 조합: 고정, 예산, 재고, 취향. 어울림과 탐색은 DB 없이, 나머지는 API로 본다."""

from itertools import product as every
from random import Random
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select
from sqlalchemy.orm import Session
from test_cart import member
from test_products import product

from app.catalog.models import Product, ProductSize
from app.catalog.virtual import lab
from app.contract import Attributes, Category, ColorName, Gender, ProductKind
from app.outfit.compose import (
    CannotCompose,
    Item,
    harmony,
    load_items,
    narrow,
    pair_harmony,
    recommend,
    score,
    search,
    tone_of,
)
from app.outfit.compose import compose as compose_items
from app.reco import home, preference, ranking
from app.reco.log import record
from app.reco.models import Action, ActionKind
from app.shop.models import User
from app.trend.looks import Guide

FULL = [Category.OUTER, Category.TOP, Category.BOTTOM, Category.SHOES, Category.LIP]


# ---------- 어울림 ----------
def test_무채색은_무엇과도_어울리고_진한_색끼리는_가깝거나_마주_봐야_한다() -> None:
    def pair(one: ColorName, other: ColorName) -> float:
        score = pair_harmony(tone_of(lab(one)), tone_of(lab(other)))
        assert score == pair_harmony(tone_of(lab(other)), tone_of(lab(one)))
        return score

    red, yellow, blue = ColorName.RED, ColorName.YELLOW, ColorName.BLUE
    for quiet in ("black", "white", "gray", "beige", "khaki", "navy", "brown"):
        assert all(pair(ColorName(quiet), color) == 1 for color in ColorName)
    near = pair(red, ColorName.PINK), pair(red, ColorName.ORANGE)
    opposite = (
        pair(red, ColorName.GREEN),
        pair(blue, ColorName.ORANGE),
        pair(yellow, ColorName.PURPLE),
    )
    assert pair(red, yellow) < 0.1
    assert min(near + opposite) > 0.5
    assert max(near + opposite) < 1
    # 색을 모르면 어울리는 것보다 낮고, 부딪히는 것보다 높다
    assert pair(red, yellow) < pair_harmony(None, tone_of(lab(red))) < 1

    def whole(*colors: ColorName) -> float:
        return harmony(
            [
                Item(UUID(int=i), Category.TOP, 1, tone_of(lab(color)), 0)
                for i, color in enumerate(colors)
            ]
        )

    # 머리부터 발끝까지 진한 한 색이면 무채색을 섞은 것보다 낮다
    orange, white = ColorName.ORANGE, ColorName.WHITE
    assert whole(orange, orange, orange) < whole(orange, white, white) == 1
    assert whole(orange) == 1


# ---------- 탐색 ----------
def some(rng: Random, part: Category, count: int) -> list[Item]:
    return [
        Item(
            UUID(int=rng.getrandbits(128)),
            part,
            rng.randrange(1_000, 100_000, 1_000),
            tone_of(lab(rng.choice(list(ColorName)))),
            rng.random(),
        )
        for _ in range(count)
    ]


def test_예산이_되면_반드시_한_벌이_나오고_넘지_않는다() -> None:
    rng = Random(67)
    for _ in range(60):
        pinned = some(rng, Category.OUTER, 1)
        options = {part: some(rng, part, 30) for part in FULL[1:]}
        least = pinned[0].price + sum(
            min(item.price for item in items) for items in options.values()
        )
        # 후보를 몇 개 남기지 않아도 가장 싼 조합은 살아 있어야 한다
        for budget in (least, least + 5_000, least + 80_000):
            look = search(pinned, narrow(options, pinned, budget, limit=3), budget)
            assert look.items[0] == pinned[0]
            assert look.price == sum(item.price for item in look.items) <= budget
            assert [item.part for item in look.items] == FULL

        with pytest.raises(CannotCompose) as error:
            narrow(options, pinned, least - 1)
        assert error.value.minimum == least


def test_빔이_넓으면_모두_계산한_것과_같다() -> None:
    rng = Random(1)
    for _ in range(10):
        options = {part: some(rng, part, 5) for part in FULL[:4]}
        budget = 150_000
        candidates = narrow(options, [], budget)
        best = max(
            score(items)
            for items in every(*candidates.values())
            if sum(item.price for item in items) <= budget
        )
        assert search([], candidates, budget, beam=10_000).score == best


def test_비싼_상품이_인기여도_예산_안에서_좋은_코디를_찾는다() -> None:
    rng = Random(3)
    missed = 0
    for _ in range(20):
        options = {
            part: [item._replace(taste=item.price / 1e5) for item in some(rng, part, 8)]
            for part in FULL[:4]
        }
        budget = 180_000
        candidates = narrow(options, [], budget)
        best = max(
            score(items)
            for items in every(*candidates.values())
            if sum(item.price for item in items) <= budget
        )
        missed += search([], candidates, budget).score < best
    assert missed <= 2


def test_DB가_준_순서가_달라도_같은_코디가_나온다() -> None:
    rng = Random(4)
    # 랭킹이 없으면 취향 점수가 모두 같아 동점이 많다
    options = {
        part: [item._replace(taste=0, price=1_000) for item in some(rng, part, 30)]
        for part in FULL
    }
    looks = compose_items([], options)
    for items in options.values():
        rng.shuffle(items)
    assert compose_items([], options) == looks


def item(part: Category, price: int, taste: float) -> Item:
    return Item(uuid4(), part, price, None, taste)


def test_살_수_없는_인기_상품이_많아도_예산_안에서_가장_좋은_것을_고른다() -> None:
    good = item(Category.TOP, 20_000, 0.5)
    dear = [item(Category.TOP, 90_000, 1) for _ in range(150)]
    # 다섯 벌을 모두 채울 만큼 있어야 나중 벌에서 우연히 찾지 못한다
    plain = [item(Category.TOP, 10_000, 0) for _ in range(6)]

    [first, *_] = compose_items([], {Category.TOP: [*dear, *plain, good]}, 30_000)

    assert first.items == (good,)


def test_점수가_같으면_싼_코디를_고른다() -> None:
    # 마음에 드는 것 둘을 함께 사면 550원이라 예산을 넘는다. 하나씩 고르면 점수가 같다
    tops = [item(Category.TOP, 300, 0.6), item(Category.TOP, 100, 0.4)]
    bottoms = [item(Category.BOTTOM, 250, 0.6), item(Category.BOTTOM, 100, 0.4)]

    [first, *_] = compose_items([], {Category.TOP: tops, Category.BOTTOM: bottoms}, 450)

    assert first.items == (tops[1], bottoms[0])
    assert first.price == 350


def test_여러_벌은_고정한_것만_겹치고_첫_번째가_가장_높다() -> None:
    rng = Random(2)
    pinned = some(rng, Category.OUTER, 1)
    looks = compose_items(pinned, {part: some(rng, part, 30) for part in FULL[1:]})

    assert len(looks) == 5
    assert looks[0].score == max(look.score for look in looks)
    everything = [item.id for look in looks for item in look.items[1:]]
    assert len(set(everything)) == len(everything) == 20


# ---------- API ----------
JACKET, PANTS = UUID(int=1), UUID(int=2)


def put(
    session: Session,
    part: str,
    color: ColorName | None = ColorName.BLACK,
    price: int | None = 10_000,
    stock: int = 1,
    **values: Any,
) -> UUID:
    item = product(
        id=values.pop("id", None) or uuid4(),
        name=values.pop("name", part),
        price=price,
        attributes=Attributes(
            category=Category(part), color=lab(color) if color else None
        ),
        sizes=[ProductSize(size="M", position=0, stock=stock)],
        **values,
    )
    session.add(item)
    session.commit()
    return UUID(str(item.id))


@pytest.fixture
def closet(session: Session) -> Session:
    """부위마다 상품이 둘씩 있다. 재킷과 바지는 하나씩 정해 둔다."""
    put(session, "outer", id=JACKET, price=100_000)
    put(session, "bottom", id=PANTS, price=30_000)
    for part in FULL:
        for price in (20_000, 40_000):
            put(session, part.value, price=price)
    return session


def compose(browser: TestClient, *pinned: UUID, **body: Any) -> Any:
    return browser.post(
        "/api/outfits/compose", json={"pinned": [str(p) for p in pinned], **body}
    )


def ids(look: dict[str, Any]) -> list[str]:
    return [item["id"] for item in look["items"]]


def parts(look: dict[str, Any]) -> list[str]:
    return [item["attributes"]["category"] for item in look["items"]]


def test_이_바지에_어울리는_코디를_만든다(client: TestClient, closet: Session) -> None:
    looks = compose(client, PANTS).json()

    assert looks
    for look in looks:
        assert str(PANTS) in ids(look)
        # 부위마다 하나씩, 파는 상품이 있는 부위를 모두 채운다
        assert parts(look) == [part.value for part in FULL]
        assert look["total"] == sum(item["price"] for item in look["items"])


def test_고정한_상품은_바뀌지_않고_예산을_지킨다(
    client: TestClient, closet: Session
) -> None:
    looks = compose(client, JACKET, PANTS, budget=200_000).json()
    assert looks
    for look in looks:
        assert {str(JACKET), str(PANTS)} <= set(ids(look))
        assert look["total"] <= 200_000

    # 재킷 100,000 + 바지 30,000 + 남은 세 부위의 최저가 60,000
    refused = compose(client, JACKET, PANTS, budget=180_000)
    assert refused.status_code == 409
    assert refused.json()["detail"] == (
        "이 예산으로는 한 벌을 채울 수 없어요. 190,000원부터 돼요"
    )
    assert compose(client, JACKET, PANTS, budget=190_000).status_code == 200

    # 모든 부위를 고정해도 예산은 지킨다
    everything = [UUID(item) for item in ids(looks[0])]
    total = looks[0]["total"]
    assert len(compose(client, *everything, budget=total).json()) == 1
    assert compose(client, *everything, budget=total - 1).status_code == 409


def test_다시_추천하면_고정한_것만_남고_본_상품은_빠진다(
    client: TestClient, closet: Session
) -> None:
    [first, *_] = compose(client, JACKET).json()

    [again, *_] = compose(client, JACKET, seen=ids(first)).json()
    assert set(ids(first)) & set(ids(again)) == {str(JACKET)}

    # 더 보여 줄 것이 없으면 본 상품을 다시 넣는다
    everything = [str(p) for p in closet.scalars(select(Product.id))]
    assert ids(compose(client, JACKET, seen=everything).json()[0]) == ids(first)


def test_품절과_합성_상품은_넣지_않는다(client: TestClient, session: Session) -> None:
    assert compose(client).status_code == 409  # 파는 상품이 없다
    gone = put(session, "top", stock=0)
    fake = put(session, "top", kind=ProductKind.SYNTHETIC)
    good = put(session, "top")
    put(session, "bottom", id=PANTS, stock=0)

    # 고정한 상품은 이미 가진 옷일 수 있어 품절이어도 둔다
    [look] = compose(client, PANTS).json()

    assert ids(look) == [str(good), str(PANTS)]
    assert (look["total"], look["available_total"]) == (20_000, 10_000)
    assert compose(client, fake).status_code == 409
    assert str(gone) not in ids(look)


@pytest.mark.parametrize("budget", [None, 1_000_000, 10_000])
@pytest.mark.parametrize("pinned", [True, False], ids=["고정", "고정 안 함"])
@pytest.mark.parametrize("stock", [1, 0], ids=["재고 있음", "품절"])
@pytest.mark.parametrize("price", [30_000, None], ids=["가격 있음", "가격 없음"])
def test_가격_재고_고정_예산을_어떻게_섞어도_상품이나_이유를_답한다(
    client: TestClient,
    closet: Session,
    price: int | None,
    stock: int,
    pinned: bool,
    budget: int | None,
) -> None:
    shoe = put(closet, "shoes", price=price, stock=stock, kind=ProductKind.REAL)
    body = {} if budget is None else {"budget": budget}

    answer = compose(client, *([shoe] if pinned else []), **body)

    if pinned and price is None and budget is not None:
        assert answer.status_code == 409
        assert answer.json()["detail"] == (
            "고정한 상품(신발)은 가격 정보가 없어서 예산에 맞출 수 없어요."
            " 예산을 풀면 코디를 볼 수 있어요"
        )
        return
    if budget == 10_000:  # 다섯 부위를 가장 싸게 채워도 모자란다
        least = 80_000 + (30_000 if pinned else 20_000)
        assert answer.status_code == 409
        assert answer.json()["detail"] == (
            f"이 예산으로는 한 벌을 채울 수 없어요. {least:,}원부터 돼요"
        )
        return
    assert answer.status_code == 200
    looks = answer.json()
    assert looks
    seen = [str(shoe) in ids(look) for look in looks]
    # 고정하면 늘 있고, 고정하지 않으면 가격과 재고가 모두 있을 때만 후보다
    assert all(seen) if pinned else any(seen) == (price is not None and stock > 0)
    for look in looks:
        prices = [item["price"] for item in look["items"]]
        assert look["total"] == sum(p for p in prices if p is not None)
        assert look["available_total"] == sum(
            item["price"] for item in look["items"] if item["price"] and item["stock"]
        )
        assert budget is None or look["total"] <= budget
        assert prices.count(None) == (pinned and price is None)


def test_색이_어울리는_쪽을_고른다(client: TestClient, session: Session) -> None:
    put(session, "bottom", ColorName.RED, id=PANTS)
    # 어울림을 보지 않으면 싼 노란색이 먼저다
    clash = put(session, "top", ColorName.YELLOW, price=9_000)
    calm = put(session, "top", ColorName.WHITE)

    looks = compose(client, PANTS).json()

    assert [ids(look)[0] for look in looks] == [str(calm), str(clash)]


def test_취향이_후보에_반영된다(session: Session) -> None:
    put(session, "bottom", id=PANTS)
    navy, gray = (
        put(session, "top", color, name=color)
        for color in (ColorName.NAVY, ColorName.GRAY)
    )
    loved = [put(session, "top", ColorName.NAVY) for _ in range(2)]
    me, other = member("a@example.com"), member("b@example.com")
    user = session.scalars(select(User.id).where(User.email == "a@example.com")).one()
    for bought in loved:
        record(session, user, ActionKind.PURCHASE, bought)
    # 인기는 회색에 있다
    for i in range(4):
        fan = User(email=f"fan{i}@example.com", password_hash="x")
        session.add(fan)
        session.flush()
        record(session, fan.id, ActionKind.PURCHASE, gray)
    session.commit()
    ranking.rebuild(session)
    preference.rebuild(session)

    mine = [ids(look)[0] for look in compose(me, PANTS).json()]
    theirs = [ids(look)[0] for look in compose(other, PANTS).json()]

    assert theirs[0] == str(gray)
    assert mine.index(str(navy)) < mine.index(str(gray))


def test_아무도_보지_않은_상품이_많이_들어와도_기록_있는_상품의_인기는_그대로다(
    session: Session,
) -> None:
    names = ("기록 없음", "한 번 봄", "찜함", "품절", "인기", "다른 부위")
    parts = ("shoes",) * 5 + ("bag",)
    known = {
        put(session, part, name=name, stock=int(name != "품절")): name
        for name, part in zip(names, parts, strict=True)
    }
    by_name = {name: product_id for product_id, name in known.items()}
    fans = [User(email=f"fan{i}@example.com", password_hash="x") for i in range(2)]
    session.add_all(fans)
    session.flush()
    for fan, kind, name in (
        (fans[0], ActionKind.VIEW, "한 번 봄"),
        (fans[0], ActionKind.WISH, "찜함"),
        (fans[0], ActionKind.CART_ADD, "품절"),
        (fans[0], ActionKind.PURCHASE, "인기"),
        (fans[1], ActionKind.PURCHASE, "인기"),
        (fans[0], ActionKind.VIEW, "다른 부위"),
    ):
        detail = {"size": "M"} if kind is ActionKind.CART_ADD else {}
        record(session, fan.id, kind, by_name[name], **detail)
    session.commit()
    ranking.rebuild(session)

    def popular() -> dict[str, float]:
        """로그인하지 않으면 취향 점수가 곧 상품의 인기다."""
        items = load_items(session, None, [Category.SHOES, Category.BAG])
        return {known[i.id]: i.taste for i, _ in items if i.id in known}

    before = popular()
    session.execute(
        insert(Product),
        [
            {
                "id": UUID(int=10_000 + n),
                "kind": ProductKind.REAL,
                "name": "새 신발",
                "price": None,
                "attributes": Attributes(category=Category.SHOES),
            }
            for n in range(10_000)
        ],
    )
    session.commit()

    assert popular() == before
    assert [before[name] for name in names] == [0, 1 / 8, 3 / 8, 5 / 8, 7 / 8, 1 / 2]
    # 홈도 같은 값을 쓴다. 품절된 상품은 홈에 나오지 않지만 견줄 때는 함께 센다
    at_home = {known[i.id]: i.popular for i in home.catalog(session) if i.id in known}
    assert at_home == {name: v for name, v in before.items() if name != "품절"}


def test_원피스를_고정하면_상의와_하의를_비운다(
    client: TestClient, closet: Session
) -> None:
    dress = put(closet, "dress")

    [look, *_] = compose(client, dress).json()

    assert parts(look) == ["outer", "dress", "shoes", "lip"]
    # 고정하지 않으면 원피스는 넣지 않는다
    assert all("dress" not in parts(x) for x in compose(client).json())
    refused = compose(client, dress, PANTS)
    assert refused.status_code == 409
    assert refused.json()["detail"] == (
        "함께 입을 수 없는 상품이에요. 하나만 고정해 주세요"
    )


def test_한_부위에_둘을_고정하거나_코디에_없는_상품은_거절한다(
    client: TestClient, closet: Session
) -> None:
    other = put(closet, "bottom")
    cream = put(closet, "skincare")

    for pinned in ((PANTS, other), (PANTS, PANTS), (cream,), (UUID(int=99),)):
        assert compose(client, *pinned).status_code == 409
    assert compose(client, budget=0).status_code == 422
    assert compose(client, score=1).status_code == 422


def test_점수는_어디에도_보이지_않는다(client: TestClient, closet: Session) -> None:
    def keys(value: Any) -> set[str]:
        if isinstance(value, dict):
            return set(value).union(*(keys(v) for v in value.values()))
        return set().union(*map(keys, value)) if isinstance(value, list) else set()

    [first, *_] = compose(client, PANTS).json()
    # 사용자가 모든 부위를 직접 골라도 그대로 돌려줄 뿐이다
    chosen = compose(client, *map(UUID, ids(first))).json()

    assert [ids(look) for look in chosen] == [ids(first)]
    assert not {"score", "harmony", "taste"} & keys(chosen + [first])


def test_대화가_부위를_정하거나_무엇을_풀지_물을_수_있다(closet: Session) -> None:
    looks = recommend(closet, pinned=[PANTS], parts=[Category.TOP])
    assert {tuple(p.attributes.category for p in look) for look in looks} == {
        (Category.TOP, Category.BOTTOM)
    }
    with pytest.raises(CannotCompose) as error:
        recommend(closet, pinned=[PANTS], parts=[Category.BAG])
    assert error.value.part is Category.BAG
    with pytest.raises(CannotCompose) as error:
        recommend(closet, pinned=[PANTS], budget=30_001)
    assert error.value.minimum == 110_000


def test_행동을_남기지_않는다(client: TestClient, closet: Session) -> None:
    me = member("a@example.com")
    assert compose(me, PANTS).status_code == 200
    assert closet.scalars(select(Action.id)).all() == []


def test_쇼핑몰_상품은_가격과_재고를_몰라도_코디에_넣고_예산이_있으면_뺀다(
    client: TestClient, session: Session
) -> None:
    mall: dict[str, Any] = {
        "price": None,
        "kind": ProductKind.REAL,
        "source": "musinsa",
        "sizes": [],
    }
    for part in ("outer", "top", "bottom"):
        session.add(
            product(name=part, attributes=Attributes(category=Category(part)), **mall)
        )
    session.commit()

    [look, *_] = compose(client).json()
    assert parts(look) == ["outer", "top", "bottom"]
    assert (look["total"], look["available_total"]) == (0, 0)

    # 총액을 모르니 예산 안이라고 말하지 않는다
    answer = compose(client, budget=1_000_000)
    assert answer.status_code == 409
    assert "예산을 풀면" in answer.json()["detail"]

    # 가격을 아는 상품이 있으면 예산 안에서는 그것만 쓴다
    known = put(session, "top", price=10_000)
    [look] = compose(client, budget=1_000_000).json()
    assert ids(look) == [str(known)]


# ---------- 성별 ----------
F, M, U = Gender.FEMALE, Gender.MALE, Gender.UNISEX


def wear(part: Category, gender: Gender | None, taste: float = 0.5) -> Item:
    return item(part, 1_000, taste)._replace(gender=gender)


def genders(items: Any) -> set[Gender | None]:
    return {it.gender for it in items}


def test_한_벌에_남녀_옷이_섞이지_않는다() -> None:
    rng = Random(7)
    options = {
        part: [wear(part, rng.choice([F, M, U, None]), rng.random()) for _ in range(40)]
        for part in FULL[:3]
    }

    looks = compose_items([], options)

    assert len(looks) == 5
    assert all(not {F, M} <= genders(look.items) for look in looks)


def test_섞을_때보다_점수가_낮아도_한쪽으로_만든다() -> None:
    best, worse = wear(Category.TOP, F, 1.0), wear(Category.TOP, M, 0.1)
    trousers, skirt = wear(Category.BOTTOM, M, 1.0), wear(Category.BOTTOM, F, 0.3)
    options = {Category.TOP: [best, worse], Category.BOTTOM: [trousers, skirt]}

    looks = compose_items([], options)

    assert [look.items for look in looks] == [(best, skirt), (worse, trousers)]


def test_고정한_옷의_성별을_따르고_모르거나_공용이면_함께_넣는다() -> None:
    options = {
        Category.BOTTOM: [
            wear(Category.BOTTOM, F, 1.0),
            wear(Category.BOTTOM, M, 0.1),
            wear(Category.BOTTOM, U, 0.1),
            wear(Category.BOTTOM, None, 0.1),
        ]
    }
    man, anyone = wear(Category.TOP, M), wear(Category.TOP, None)

    looks = compose_items([man], options)
    assert {look.items[1].gender for look in looks} == {M, U, None}

    assert compose_items([anyone], options)[0].items[1].gender is F


def test_남녀_옷을_함께_고정했으면_나머지를_가리지_않는다() -> None:
    pinned = [wear(Category.OUTER, F), wear(Category.TOP, M)]
    options = {Category.BOTTOM: [wear(Category.BOTTOM, F), wear(Category.BOTTOM, M)]}

    assert len(compose_items(pinned, options)) == 2


def test_예산이_모자라면_더_싸게_되는_쪽의_금액을_알려_준다() -> None:
    options = {
        part: [
            wear(part, F)._replace(price=30_000),
            wear(part, M)._replace(price=20_000),
        ]
        for part in (Category.TOP, Category.BOTTOM)
    }

    with pytest.raises(CannotCompose) as error:
        compose_items([], options, 10_000)
    assert error.value.minimum == 40_000
    assert genders(compose_items([], options, 40_000)[0].items) == {M}


def test_사진을_따라_입을_때도_섞지_않는다() -> None:
    skirt = wear(Category.BOTTOM, F)
    his, hers = wear(Category.TOP, M, 1.0), wear(Category.TOP, F, 0.1)
    guide = Guide(Category.BOTTOM, {skirt.id: 1.0, his.id: 1.0})

    [look] = compose_items(
        [], {Category.TOP: [his, hers], Category.BOTTOM: [skirt]}, guides=[guide]
    )

    assert [it.id for it in look.items] == [hers.id, skirt.id]


def test_고정한_옷과_성별이_맞는_상품이_없으면_이유를_알린다(
    session: Session,
) -> None:
    shirt = put(session, "top", name="남자 셔츠", gender=M)
    put(session, "bottom", name="남자 바지", gender=M)
    skirt = put(session, "bottom", name="여자 치마", gender=F)

    looks = recommend(session, pinned=[shirt])
    assert [[p.name for p in look] for look in looks] == [["남자 셔츠", "남자 바지"]]

    with pytest.raises(CannotCompose, match="성별"):
        recommend(session, pinned=[shirt], parts=[Category.BOTTOM], only=[skirt])
