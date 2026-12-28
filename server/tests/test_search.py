"""말로 찾기: 말을 조건으로 읽고, 조건으로 거른 안에서 단어와 뜻으로 찾는다."""

import json
import time
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_products import product

from app.catalog.models import Product, ProductEmbedding, ProductSize
from app.contract import Attributes, Embedding, ProductKind
from app.search import index, reader
from app.search.engine import fuse
from app.search.reader import Reply, SearchConditions


# ---------- 읽기 ----------
def heard(client: TestClient, said: str) -> dict[str, Any]:
    """비어 있지 않은 조건만."""
    response = client.get("/api/search/conditions", params={"q": said})
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["sample"], body["failed"]) == (True, False)
    found = {k: v for k, v in body["conditions"].items() if v not in ([], None, "")}
    return found | ({"ignored": body["ignored"]} if body["ignored"] else {})


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        (
            "면접 때 입을 단정한 남색 재킷, 10만 원 이하",
            {
                "kinds": ["jacket"],
                "colors": ["navy"],
                "moods": ["formal"],
                "max_price": 100_000,
                "text": "면접",
            },
        ),
        # 띄어쓰기와 조사가 달라도 같다
        ("남색재킷을 찾아줘", {"kinds": ["jacket"], "colors": ["navy"]}),
        ("비건 레더 스커트", {"kinds": ["skirt"], "materials": ["faux_leather"]}),
        ("긴 치마", {"kinds": ["long_skirt"]}),
        ("체크 셔츠나 니트", {"kinds": ["shirt", "knit"], "patterns": ["check"]}),
        # 아는 낱말로 시작해도 다른 말이면 단어로 찾는다
        ("면접 립밤 울트라", {"text": "면접 립밤 울트라"}),
        # 빼라는 말을 넣으라는 말로 읽지 않는다
        (
            "검정이나 남색 말고 흰 셔츠",
            {
                "kinds": ["shirt"],
                "colors": ["white"],
                "ignored": ["검정이나", "남색 말고"],
            },
        ),
        ("로고 없는 후드", {"kinds": ["hoodie"], "ignored": ["로고 없는"]}),
        # 읽지 못한 가격은 못 썼다고 알린다
        ("백만원 이하 코트", {"kinds": ["coat"], "ignored": ["백만원", "이하"]}),
    ],
)
def test_말을_조건으로_읽는다(
    client: TestClient, said: str, expected: dict[str, Any]
) -> None:
    assert heard(client, said) == expected


@pytest.mark.parametrize(
    ("said", "low", "high"),
    [
        ("10만 원 이하", None, 100_000),
        ("29,900원까지", None, 29_900),
        ("2만5천원 미만", None, 24_999),
        ("십오만 원 안 넘는", None, 150_000),
        ("이만오천원 이하", None, 25_000),
        ("5만원 이상", 50_000, None),
        ("5만원 초과", 50_001, None),
        ("5~10만원", 50_000, 100_000),
        ("5만 원에서 10만 원 사이", 50_000, 100_000),
        ("5만원 이상 10만원 이하", 50_000, 100_000),
        ("3만원대", 30_000, 39_999),
        ("10만원대", 100_000, 199_999),
        ("10만원 정도", 80_000, 120_000),
    ],
)
def test_가격_표현을_읽는다(
    client: TestClient, said: str, low: int | None, high: int | None
) -> None:
    prices = {"min_price": low, "max_price": high}
    expected = {name: value for name, value in prices.items() if value is not None}
    assert heard(client, said) == expected


@pytest.mark.parametrize(
    "answer",
    [
        "죄송하지만 답할 수 없어요",
        json.dumps({"conditions": {"colors": ["청록"]}}),
        json.dumps({"conditions": {"kinds": ["jacket"], "season": "winter"}}),
        json.dumps({"conditions": {"min_price": 9, "max_price": 1}}),
        TimeoutError(),
    ],
    ids=["JSON 아님", "모르는 값", "모르는 속성", "거꾸로 된 가격", "오류"],
)
def test_형식에_맞지_않는_답은_버리고_단어로_찾는다(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, answer: str | Exception
) -> None:
    def ask(said: str) -> Reply:
        if isinstance(answer, Exception):
            raise answer
        return Reply(answer, sample=False)

    monkeypatch.setattr(reader, "ask", ask)

    body = client.get("/api/search/conditions", params={"q": "남색 재킷"}).json()

    assert body["failed"] is True
    assert body["conditions"] == SearchConditions(text="남색 재킷").model_dump(
        mode="json"
    )


def test_답이_늦으면_기다리지_않는다(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def slow(said: str) -> Reply:
        time.sleep(0.5)
        return Reply("{}", sample=False)

    monkeypatch.setattr(reader, "ask", slow)
    monkeypatch.setattr(reader, "TIMEOUT", 0.01)

    body = client.get("/api/search/conditions", params={"q": "재킷"}).json()

    assert (body["failed"], body["conditions"]["text"]) == (True, "재킷")


# ---------- 찾기 ----------
def item(
    name: str, category: str, price: int | None = 50_000, **values: Any
) -> Product:
    attributes: dict[str, Any] = {"category": category}
    if color := values.pop("color", None):
        attributes["color"] = {"name": color, "l": 50, "a": 0, "b": 0}
    attributes |= {k: values.pop(k) for k in ("moods", "materials") if k in values}
    stock = values.pop("stock", 5)
    return product(
        name=name,
        price=price,
        attributes=Attributes.model_validate(attributes),
        sizes=[ProductSize(size="M", position=0, stock=stock)],
        **values,
    )


def catalog(session: Session) -> None:
    session.add_all(
        [
            item("울 네이비 싱글 재킷", "outer", 90_000, color="navy", brand="가"),
            item(
                "코튼 네이비 싱글 재킷",
                "outer",
                100_000,
                color="navy",
                moods=["formal"],
                brand="나",
            ),
            item("리넨 네이비 싱글 재킷", "outer", 100_001, color="navy"),
            item("울 블랙 싱글 재킷", "outer", 80_000, color="black", stock=0),
            item("울 네이비 코트", "outer", 70_000, color="navy"),
            item("데님 청바지", "bottom", 40_000, color="blue"),
            item("벨벳 틴트", "lip", 12_000),
            item("Navy Canvas Tote", "bag", None, color="navy", stock=0),
            item("합성 재킷", "outer", 10_000, kind=ProductKind.SYNTHETIC),
        ]
    )
    session.commit()
    index.run()


def body(client: TestClient, **params: Any) -> dict[str, Any]:
    response = client.get("/api/search", params=params)
    assert response.status_code == 200, response.text
    found: dict[str, Any] = response.json()
    return found


def names(client: TestClient, **params: Any) -> list[str]:
    return [found["name"] for found in body(client, **params)["items"]]


def said(client: TestClient, words: str) -> dict[str, Any]:
    """화면처럼 읽은 조건을 그대로 찾기에 넘긴다."""
    read = client.get("/api/search/conditions", params={"q": words}).json()
    return {k: v for k, v in read["conditions"].items() if v not in ([], None, "")}


@pytest.mark.usefixtures("search")
def test_말로_찾으면_꼭_지킬_조건으로_거르고_잘_맞는_것이_앞에_온다(
    client: TestClient, session: Session
) -> None:
    catalog(session)
    conditions = said(client, "면접 때 입을 단정한 남색 재킷, 10만 원 이하")

    found = body(client, **conditions)

    assert [p["name"] for p in found["items"]] == [
        "코튼 네이비 싱글 재킷",  # 단정하다
        "울 네이비 싱글 재킷",
    ]
    assert (found["total"], found["real_total"], found["capped"]) == (2, 2, False)
    assert found["brands"] == ["가", "나"]
    assert found["loose"] is True  # '면접'이 적힌 상품은 없다


@pytest.mark.usefixtures("search")
@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"text": "벨벳"}, ["벨벳 틴트"]),
        ({"text": "바지"}, ["데님 청바지"]),  # Nori가 합친 말을 나눈다
        ({"text": "navy tote"}, ["Navy Canvas Tote"]),
        ({"text": "우주선"}, []),
        ({}, []),
        ({"categories": "bag"}, ["Navy Canvas Tote"]),
        # 가격 조건이 있으면 가격이 없는 상품은 나오지 않는다
        ({"categories": "bag", "max_price": 1_000_000}, []),
        ({"categories": "bag", "min_price": 0}, []),
        ({"categories": "bag", "in_stock": True}, []),
        ({"kinds": "jacket", "categories": "lip", "max_price": 50_000}, ["벨벳 틴트"]),
        ({"categories": "outer", "kinds": "coat"}, ["울 네이비 코트"]),
        ({"kinds": "jacket", "brand": "나"}, ["코튼 네이비 싱글 재킷"]),
        ({"kinds": "jacket", "in_stock": True, "colors": "black"}, []),
        (
            {"colors": "navy", "sort": "price_asc"},
            [
                "울 네이비 코트",
                "울 네이비 싱글 재킷",
                "코튼 네이비 싱글 재킷",
                "리넨 네이비 싱글 재킷",
                "Navy Canvas Tote",
            ],
        ),
        (
            {"colors": "navy", "sort": "price_desc", "offset": 3},
            ["울 네이비 코트", "Navy Canvas Tote"],
        ),
    ],
)
def test_조건으로_찾는다(
    client: TestClient,
    session: Session,
    params: dict[str, Any],
    expected: list[str],
) -> None:
    catalog(session)

    assert names(client, **params) == expected


@pytest.mark.usefixtures("search")
def test_색인이_낡아도_조건을_어긴_상품이_없고_DB의_가격과_재고가_나온다(
    client: TestClient, session: Session
) -> None:
    raised = item("오른 재킷", "outer", 50_000, color="navy")
    unpriced = item("가격이 사라진 재킷", "outer", 50_000, color="navy")
    recolored = item("색을 고친 재킷", "outer", 50_000, color="navy")
    moved = item("종류를 고친 재킷", "outer", 50_000, color="navy")
    removed = item("지운 재킷", "outer", 50_000, color="navy")
    hidden = item("합성이 된 재킷", "outer", 50_000, color="navy")
    sold = item("다 팔린 재킷", "outer", 50_000, color="navy", stock=3)
    session.add_all([raised, unpriced, recolored, moved, removed, hidden, sold])
    session.commit()
    index.run()
    # 색인을 다시 만들지 않고 DB만 바꾼다
    raised.price = 100_001
    unpriced.price = None
    recolored.attributes = Attributes(category=recolored.attributes.category)
    moved.attributes = Attributes.model_validate(
        moved.attributes.model_dump() | {"category": "top"}
    )
    session.delete(removed)
    hidden.kind = ProductKind.SYNTHETIC
    sold.price, sold.sizes[0].stock = 45_000, 0
    session.commit()

    wanted = {"kinds": "jacket", "colors": "navy", "max_price": 100_000}
    found = body(client, **wanted)

    assert [(p["name"], p["price"], p["stock"]) for p in found["items"]] == [
        ("다 팔린 재킷", 45_000, 0)
    ]
    assert found["total"] == 1
    assert names(client, **wanted, in_stock=True) == []


@pytest.mark.usefixtures("search")
def test_바뀐_것이_있을_때만_색인을_다시_만든다(
    client: TestClient, session: Session
) -> None:
    catalog(session)
    assert index.run() is None

    session.add(item("새 후드", "top"))
    session.commit()
    assert index.run() == 9  # 합성 상품은 넣지 않는다
    assert names(client, text="후드") == ["새 후드"]


@pytest.mark.usefixtures("search")
def test_뜻이_비슷한_상품을_단어_검색과_합치고_조건은_지킨다(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """진짜 임베딩은 아직 없어서(#127) 벡터를 직접 넣는다."""
    close = {
        "면접 셔츠": (0.6, 0.8),
        "반듯한 셔츠": (1.0, 0.0),  # 단어는 없지만 뜻이 가장 가깝다
        "캠핑 셔츠": (0.0, 1.0),
    }
    products = [item(name, "top", 30_000) for name in close]
    products.append(item("비싼 셔츠", "top", 90_000))
    session.add_all(products)
    session.flush()
    for made in products:
        vector = list(close.get(made.name, (1.0, 0.0)))
        session.add(ProductEmbedding(product_id=made.id, model="진짜", vector=vector))
    session.commit()
    meaning = Embedding(model="진짜", vector=(1.0, 0.0))
    monkeypatch.setattr(reader, "EMBEDDING", "진짜")
    monkeypatch.setattr(reader, "embed", lambda conditions: meaning)
    index.run()

    found = names(client, text="면접", max_price=50_000)

    assert found == ["면접 셔츠", "반듯한 셔츠", "캠핑 셔츠"]


def test_두_순위에_모두_든_상품이_앞선다() -> None:
    one, two, three = (UUID(int=n) for n in range(3))
    scores = fuse([[one, two], [three, two]])
    assert max(scores, key=lambda found: scores[found]) == two
    assert scores[one] == scores[three]


@pytest.mark.usefixtures("search")
def test_색인을_만들기_전에는_준비되지_않았다고_한다(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.search.engine.ALIAS", "nothing-yet")
    assert client.get("/api/search", params={"text": "재킷"}).status_code == 503


@pytest.mark.parametrize("url", [None, "http://127.0.0.1:9"])
def test_검색_엔진이_꺼져도_나머지는_그대로_돈다(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
    url: str | None,
) -> None:
    if url:
        monkeypatch.setenv("SEARCH_URL", url)
    else:
        monkeypatch.delenv("SEARCH_URL", raising=False)
    session.add(item("셔츠", "top"))
    session.commit()

    response = client.get("/api/search", params={"kinds": "shirt"})
    assert response.status_code == 503
    assert response.json() == {"detail": "지금은 검색할 수 없어요"}
    assert client.get("/api/products").json()["total"] == 1
    assert heard(client, "셔츠") == {"kinds": ["shirt"]}


@pytest.mark.parametrize(
    "params",
    [
        {"min_price": 2, "max_price": 1},
        {"max_price": 10**12},
        {"colors": "청록"},
        {"text": "가" * 201},
    ],
)
def test_잘못된_조건은_받지_않는다(client: TestClient, params: dict[str, Any]) -> None:
    assert client.get("/api/search", params=params).status_code == 422
