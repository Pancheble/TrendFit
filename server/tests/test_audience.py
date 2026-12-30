"""추천에 넣을 상품. 성별은 고른 쪽과 공용만, 실제 상품이 있으면 가상 상품은 뺀다."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_compose import compose
from test_home import batch, join, wish
from test_products import product

from app.catalog.audience import Cell, allowed
from app.catalog.marketplace import fill_genders, gender_in, register
from app.catalog.models import Product, ProductSize, Seller
from app.contract import Attributes, Category, Fit, Gender, ProductKind
from app.trend.looks import Example, Found, Share, save

MALE, FEMALE, UNISEX, UNKNOWN = Gender
REAL, VIRTUAL = ProductKind.REAL, ProductKind.VIRTUAL_SELLER


def cell(
    gender: Gender, kind: ProductKind = REAL, part: Category = Category.TOP
) -> Cell:
    return Cell(part, gender, kind, True)


def put(
    session: Session,
    part: str,
    gender: Gender = UNKNOWN,
    kind: ProductKind = REAL,
    **values: Any,
) -> UUID:
    number = uuid4()
    session.add(
        product(
            id=number,
            name=f"{part} {gender.value} {kind.value}",
            kind=kind,
            gender=gender,
            attributes=Attributes(category=Category(part), fit=Fit.REGULAR),
            sizes=[ProductSize(size="M", position=0, stock=3)],
            **values,
        )
    )
    session.commit()
    return number


def choose(browser: TestClient, side: str | None) -> None:
    answer = browser.put("/api/me/clothes-for", json={"clothes_for": side})
    assert answer.status_code == 200
    assert browser.get("/api/me/clothes-for").json() == {"clothes_for": side}


def shown(browser: TestClient) -> set[str]:
    """홈의 옷 탭에 나온 상품의 성별."""
    [clothes] = [
        tab
        for tab in browser.get("/api/home").json()["tabs"]
        if tab["tab"] == "clothes"
    ]
    return {item["product"]["gender"] for item in clothes["items"]}


# ---------- 규칙 ----------
def test_고른_쪽과_공용만_남기고_모르는_것은_공용으로_치지_않는다() -> None:
    cells = [cell(gender) for gender in Gender]
    assert allowed(cells, MALE) == {cell(MALE), cell(UNISEX)}
    assert allowed(cells, FEMALE) == {cell(FEMALE), cell(UNISEX)}
    assert allowed(cells) == set(cells)


def test_맞는_것이_없는_분류에서만_모르는_것을_쓰고_반대쪽은_쓰지_않는다() -> None:
    assert allowed([cell(FEMALE), cell(UNKNOWN)], MALE) == {cell(UNKNOWN)}
    assert allowed([cell(FEMALE)], MALE) == set()


def test_모르는_원피스는_남성에게만_추천하지_않는다() -> None:
    dress = cell(UNKNOWN, part=Category.DRESS)
    assert allowed([dress], MALE) == set()
    assert allowed([dress], FEMALE) == allowed([dress]) == {dress}


def test_화장품은_성별로_거르지_않는다() -> None:
    lip = cell(FEMALE, part=Category.LIP)
    assert allowed([lip], MALE) == {lip}


def test_실제_상품이_있는_분류에서만_가상_상품을_뺀다() -> None:
    shoes = cell(UNKNOWN, VIRTUAL, Category.SHOES)
    cells = [cell(UNKNOWN), cell(UNKNOWN, VIRTUAL), shoes]
    assert allowed(cells) == {cell(UNKNOWN), shoes}
    # 가격을 모르는 실제 상품은 가상 상품을 밀어내지 않는다
    bare = cell(UNKNOWN)._replace(priced=False)
    assert allowed([bare, cell(UNKNOWN, VIRTUAL)]) == {bare, cell(UNKNOWN, VIRTUAL)}


def test_가상_상품으로_시작한_코디는_가상_상품으로_채운다() -> None:
    cells = [cell(MALE), cell(UNKNOWN, VIRTUAL)]
    assert allowed(cells, MALE, samples=True) == {cell(UNKNOWN, VIRTUAL)}


# ---------- API ----------
@pytest.fixture
def shop(session: Session) -> Session:
    for part in ("top", "bottom"):
        for gender in Gender:
            put(session, part, gender)
    return session


def test_홈은_고른_옷만_보이고_고르지_않으면_거르지_않는다(shop: Session) -> None:
    browser, _ = join(shop, "a")
    assert shown(browser) == {g.value for g in Gender}
    choose(browser, "male")
    assert shown(browser) == {"male", "unisex"}
    choose(browser, "female")
    assert shown(browser) == {"female", "unisex"}
    choose(browser, None)
    assert shown(browser) == {g.value for g in Gender}


def test_기록으로_만든_홈도_같고_바꾸면_배치를_기다리지_않고_반대쪽을_뺀다(
    shop: Session,
) -> None:
    browser, _ = join(shop, "a")
    wish(browser, put(shop, "top", MALE))
    choose(browser, "male")
    batch(shop)
    assert shown(browser) == {"male", "unisex"}

    choose(browser, "female")
    assert shown(browser) == {"unisex"}
    assert batch(shop) == 1
    assert shown(browser) == {"female", "unisex"}


def test_공용_상품은_하나를_양쪽에서_찾고_목록은_고를_때만_거른다(
    shop: Session, client: TestClient
) -> None:
    def ids(**params: str) -> set[str]:
        found = client.get("/api/products", params={"category": "top", **params}).json()
        return {item["id"] for item in found["items"]}

    male, female = ids(clothes_for="male"), ids(clothes_for="female")
    assert (len(ids()), len(male), len(female), len(male & female)) == (4, 2, 2, 1)
    assert client.get("/api/products?clothes_for=unknown").status_code == 422


def test_고른_옷은_목록과_상품_화면을_막지_않는다(shop: Session) -> None:
    browser, _ = join(shop, "a")
    choose(browser, "male")
    listed = browser.get("/api/products").json()
    assert listed["total"] == 8
    for item in listed["items"]:
        assert browser.get(f"/api/products/{item['id']}").status_code == 200


def test_코디는_고정한_옷의_성별을_프로필보다_먼저_따른다(shop: Session) -> None:
    browser, _ = join(shop, "a")
    choose(browser, "male")

    def bottoms(*pinned: UUID) -> set[str]:
        looks = compose(browser, *pinned).json()
        return {
            item["gender"]
            for look in looks
            for item in look["items"]
            if item["attributes"]["category"] == "bottom"
        }

    assert bottoms() == {"male", "unisex"}
    assert bottoms(put(shop, "outer", FEMALE)) == {"female", "unisex"}
    assert bottoms(put(shop, "outer", UNISEX)) == {"male", "unisex"}


def test_누구_옷인지_몰라도_한_벌에_남성용과_여성용을_섞지_않는다(
    shop: Session, client: TestClient
) -> None:
    shoes = put(shop, "shoes", MALE)
    looks = compose(client).json()
    assert len(looks) > 1
    for look in looks:
        assert not {"male", "female"} <= {item["gender"] for item in look["items"]}
    everything = [item["id"] for look in looks for item in look["items"]]
    assert len(everything) == len(set(everything))
    # 이미 섞어 입은 것은 말리지 않는다
    mixed = compose(client, shoes, put(shop, "outer", FEMALE))
    assert mixed.status_code == 200
    # 예산을 넘으면 양쪽 가운데 싼 값부터 알린다
    poor = compose(client, budget=1).json()["detail"]
    assert "부터 돼요" in poor


def test_실제_상품에는_가상_상품을_맞추지_않는다(
    session: Session, client: TestClient
) -> None:
    seller = Seller(name="연습옷장")
    session.add(seller)
    session.flush()
    for _ in range(3):
        put(session, "bottom", kind=VIRTUAL, seller_id=seller.id)
    put(session, "bottom")
    real = put(session, "top")
    fake = put(session, "top", kind=VIRTUAL, seller_id=seller.id)

    def kinds(pinned: UUID) -> set[str]:
        return {
            item["kind"]
            for look in compose(client, pinned).json()
            for item in look["items"]
        }

    assert kinds(real) == {"real"}
    assert kinds(fake) == {"virtual_seller"}


def test_다시_수집해도_확인한_성별은_남는다(session: Session) -> None:
    def collected(gender: Gender) -> Product:
        return product(
            id=UUID(int=9),
            source="musinsa",
            source_url="https://www.musinsa.com/products/9",
            detail_image_urls=["https://image.msscdn.net/9.jpg"],
            gender=gender,
        )

    for told, kept in ((MALE, MALE), (UNKNOWN, MALE), (UNISEX, UNISEX)):
        register(session, collected(told))
        assert (
            session.get_one(Product, UUID(int=9), populate_existing=True).gender is kept
        )


# ---------- 트렌드 사진(app.trend.looks) ----------
def photo(session: Session, part: str, *close: UUID) -> None:
    """part의 옷이 유행하고, 그 옷을 입은 사진 한 장이 close와 닮았다."""
    up = {source: Share(0.0, 0.1, 9) for source in ("YouTube", "Instagram")}
    taken = datetime(2026, 12, 1, tzinfo=UTC)
    products = {product_id: 1.0 for product_id in close}
    look = Example(
        "https://example.com/1", "YouTube", taken, 1.0, Category(part), products
    )
    assert save(session, [Found("유행하는 옷", up, examples=[look])]) == 1


@pytest.mark.parametrize(
    ("name", "gender"),
    [
        ("유니클로 여성 트렌치 코트", Gender.FEMALE),
        ("Women's wide denim", Gender.FEMALE),
        ("남성 다운 패딩 자켓", Gender.MALE),
        ("MEN 옥스포드 셔츠", Gender.MALE),
        ("[UNISEX] 와이드 밴딩 슬랙스", Gender.UNISEX),
        ("남녀공용 기모 후드", Gender.UNISEX),
        # 안 적었거나 둘 다 적은 것은 공용으로 치지 않는다
        ("오버핏 맨투맨 블랙", Gender.UNKNOWN),
        ("남성 여성 니트", Gender.UNKNOWN),
    ],
)
def test_상품명에_적힌_성별만_읽는다(name: str, gender: Gender) -> None:
    assert gender_in(name) is gender


def test_이미_등록한_상품은_모르는_성별만_상품명으로_채운다(session: Session) -> None:
    named, plain, checked = (
        Product(
            id=uuid4(),
            kind=ProductKind.REAL,
            source="ably",
            gender=gender,
            name=name,
            attributes=Attributes(category=Category.TOP),
        )
        for name, gender in [
            ("여성 니트", Gender.UNKNOWN),
            ("베이직 니트", Gender.UNKNOWN),
            ("여성 니트", Gender.UNISEX),
        ]
    )
    session.add_all([named, plain, checked])
    session.commit()

    assert fill_genders(session) == 1
    assert fill_genders(session) == 0
    assert [named.gender, plain.gender, checked.gender] == [
        Gender.FEMALE,
        Gender.UNKNOWN,
        Gender.UNISEX,
    ]


def test_트렌드_사진을_따라도_고른_쪽과_공용만_입힌다(shop: Session) -> None:
    trendy = {side: put(shop, "bottom", side) for side in (MALE, FEMALE, UNISEX)}
    photo(shop, "bottom", *trendy.values())
    browser, _ = join(shop, "a")
    for side, other in ((MALE, FEMALE), (FEMALE, MALE)):
        choose(browser, side.value)
        looks = compose(browser).json()
        shown = {item["id"] for look in looks for item in look["items"]}
        # 맨 앞이 사진을 따라 입은 코디다. 공용도 양쪽에서 쓴다
        first = {item["id"] for item in looks[0]["items"]}
        assert first & {str(trendy[side]), str(trendy[UNISEX])}
        assert str(trendy[other]) not in shown
        assert other not in {item["gender"] for look in looks for item in look["items"]}


def test_고른_쪽에_없는_유행은_건너뛰고_전과_같이_추천한다(shop: Session) -> None:
    skirt = put(shop, "bottom", FEMALE)
    top = put(shop, "top", MALE, price=90_000)
    for part in ("bottom", "shoes"):
        browser, _ = join(shop, part)
        choose(browser, "male")
        before = compose(browser).json()
        # 신발은 여성용뿐이라 남성에게는 부위가 통째로 빈다
        trendy = skirt if part == "bottom" else put(shop, "shoes", FEMALE)
        photo(shop, part, trendy, top)
        assert compose(browser).json() == before


def test_누구_옷인지_모르면_트렌드_사진을_따라도_섞지_않는다(
    shop: Session, client: TestClient
) -> None:
    close = [
        put(shop, part, side) for part in ("top", "bottom") for side in (MALE, FEMALE)
    ]
    photo(shop, "bottom", *close)
    looks = compose(client).json()
    assert {item["id"] for item in looks[0]["items"]} <= {str(id) for id in close}
    for look in looks:
        assert not {"male", "female"} <= {item["gender"] for item in look["items"]}
    everything = [item["id"] for look in looks for item in look["items"]]
    assert len(everything) == len(set(everything))


def test_트렌드_사진이_가상_상품과_닮아도_실제_상품_추천에_섞지_않는다(
    shop: Session, client: TestClient
) -> None:
    fake = [put(shop, part, kind=VIRTUAL) for part in ("top", "bottom")]
    before = compose(client).json()
    photo(shop, "bottom", *fake)
    assert compose(client).json() == before


def test_예산이_있으면_가격을_아는_것_안에서_성별을_따진다(
    client: TestClient, session: Session
) -> None:
    put(session, "top", MALE, source="musinsa", price=None)
    known = put(session, "top", price=20_000)
    me, _ = join(session, "a")
    choose(me, "male")

    # 예산이 없으면 남성용이 있으니 성별을 모르는 상품은 쓰지 않는다
    [look] = compose(me).json()
    assert [item["gender"] for item in look["items"]] == ["male"]
    # 예산이 있으면 가격을 모르는 남성용은 후보가 아니다
    [look] = compose(me, budget=50_000).json()
    assert [item["id"] for item in look["items"]] == [str(known)]
