"""트렌드 배치와 API. 데이터랩만 가짜로 바꾼다. 여기 나오는 검색량은 모두 만든 값이다."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.catalog.virtual import build
from app.contract import Attributes, Category, ProductKind
from app.trend import batch, datalab, router
from app.trend.keywords import PATH, Keyword, load
from app.trend.models import DatalabCalls, PhotoTrend, Trend

TODAY = date(2026, 12, 24)  # 목요일
LAST = date(2026, 12, 14)  # 끝난 마지막 주의 월요일
COAT = Keyword(name="롱코트", words=("롱코트", "울 롱코트"))
JACKET = Keyword(name="가죽 재킷", words=("가죽자켓",))
Values = dict[date, float]


def flat(level: float = 50.0) -> Values:
    return {LAST - timedelta(weeks=i): level for i in range(520)}


def risen(weeks: int = 20) -> Values:
    """작년까지 평평하다가 두 배로 올라 유지된다."""
    values = flat(40)
    for i in range(weeks):
        values[LAST - timedelta(weeks=i)] = 90.0
    return values


class FakeDatalab:
    def __init__(self) -> None:
        self.answers: dict[str, Values | int | Exception] = {}
        self.asked: list[dict[str, Any]] = []

    def send(self, body: dict[str, Any]) -> tuple[int, Any]:
        self.asked.append(body)
        name = body["keywordGroups"][0]["groupName"]
        answer = self.answers.get(name, 500)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, int):
            return answer, None
        data = [
            {"period": day.isoformat(), "ratio": value}
            for day, value in sorted(answer.items())
        ]
        return 200, {"results": [{"title": name, "data": data}]}


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeDatalab:
    found = FakeDatalab()
    monkeypatch.setattr(datalab, "send", found.send)
    monkeypatch.setattr(datalab, "today", lambda: TODAY)
    monkeypatch.setattr("app.trend.datalab.time.sleep", lambda _: None)
    monkeypatch.setattr(router, "load", lambda: [COAT, JACKET])
    return found


def listed(client: TestClient) -> dict[str, dict[str, Any]]:
    body = client.get("/api/trends").json()
    return {item["keyword"]: item for item in body["items"]}


def test_키워드마다_유형과_점수와_이유와_날짜가_나온다(
    session: Session, client: TestClient, fake: FakeDatalab
) -> None:
    fake.answers = {"가죽자켓": risen(), "롱코트": flat()}

    assert batch.run(session, [COAT, JACKET]) == 2

    [found] = client.get("/api/trends").json()["items"]  # 평평한 말은 나오지 않는다
    assert found["keyword"] == "가죽 재킷"
    assert found["type"] == "steady"
    assert 0 < found["score"] <= 100
    # 4주 합으로 재서, 오른 지 20주째에 19주째라고 나온다
    assert "19주째" in found["reason"]
    assert found["year_on_year"] == 125
    assert found["week"] == LAST.isoformat()
    assert datetime.fromisoformat(found["judged_at"]) <= datetime.now(UTC)


def test_검색량은_저장하지_않는다(
    session: Session, client: TestClient, fake: FakeDatalab
) -> None:
    fake.answers = {"가죽자켓": risen()}
    batch.run(session, [JACKET])
    client.get("/api/trends/가죽 재킷/graph")

    assert {column.name for column in Trend.__table__.columns} == {
        "keyword",
        "type",
        "score",
        "reason",
        "year_on_year",
        "week",
        "judged_at",
    }
    assert {c.name for c in DatalabCalls.__table__.columns} == {"day", "count"}


@pytest.mark.parametrize(
    "trouble",
    [500, 429, TimeoutError(), {}, {LAST - timedelta(weeks=1): 50.0}],
    ids=["오류", "한도", "시간 초과", "빈 응답", "지난주 값이 아직 없음"],
)
def test_자료가_안_들어오면_마지막_판정과_날짜를_유지한다(
    session: Session, client: TestClient, fake: FakeDatalab, trouble: Any
) -> None:
    fake.answers = {"가죽자켓": risen()}
    batch.run(session, [JACKET])
    before = listed(client)

    fake.answers = {"가죽자켓": trouble}
    assert batch.run(session, [JACKET]) == 0

    assert listed(client) == before


def test_키워드_하나가_안_돼도_나머지는_판정한다(
    session: Session, client: TestClient, fake: FakeDatalab
) -> None:
    fake.answers = {"롱코트": 500, "가죽자켓": risen()}

    assert batch.run(session, [COAT, JACKET]) == 1
    assert set(listed(client)) == {"가죽 재킷"}


@pytest.mark.parametrize("status", [401, 403])
def test_키가_틀리면_더_묻지_않는다(
    session: Session, fake: FakeDatalab, status: int
) -> None:
    fake.answers = {"롱코트": status, "가죽자켓": risen()}

    assert batch.run(session, [COAT, JACKET]) == 0
    assert len(fake.asked) == 1


def test_키가_없으면_부르지_않고_마지막_판정을_둔다(
    session: Session,
    client: TestClient,
    fake: FakeDatalab,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake.answers = {"가죽자켓": risen()}
    batch.run(session, [JACKET])
    monkeypatch.undo()
    monkeypatch.delenv("DATALAB_CLIENT_ID", raising=False)

    assert batch.run(session, [JACKET]) == 0
    assert set(listed(client)) == {"가죽 재킷"}


def test_목록에서_뺀_키워드는_사라진다(
    session: Session, client: TestClient, fake: FakeDatalab
) -> None:
    fake.answers = {"롱코트": risen(), "가죽자켓": risen()}
    batch.run(session, [COAT, JACKET])

    batch.run(session, [JACKET])

    assert set(listed(client)) == {"가죽 재킷"}


def test_한_번도_판정하지_않았으면_비어_있다(
    session: Session, client: TestClient
) -> None:
    assert client.get("/api/trends").json() == {
        "items": [],
        "photos": [],
        "judged_at": None,
    }


def test_그래프는_계절을_뺀_값이고_볼_때마다_다시_받는다(
    session: Session, client: TestClient, fake: FakeDatalab
) -> None:
    fake.answers = {"가죽자켓": risen()}

    body = client.get("/api/trends/가죽 재킷/graph").json()
    client.get("/api/trends/가죽 재킷/graph")

    assert len(fake.asked) == 2
    assert len(body["points"]) == 104
    assert body["points"][-1]["week"] == LAST.isoformat()
    assert body["points"][0]["value"] == pytest.approx(100, abs=1)
    assert body["points"][-1]["value"] == pytest.approx(225, abs=5)


def test_그래프를_못_받으면_판정은_그대로_보인다(
    session: Session, client: TestClient, fake: FakeDatalab
) -> None:
    fake.answers = {"가죽자켓": risen()}
    batch.run(session, [JACKET])
    fake.answers = {"가죽자켓": 500}

    assert client.get("/api/trends/가죽 재킷/graph").status_code == 503
    assert set(listed(client)) == {"가죽 재킷"}
    assert client.get("/api/trends/없는 말/graph").status_code == 404


def test_그래프가_한_달_한도를_다_쓰지_못한다(
    session: Session,
    client: TestClient,
    fake: FakeDatalab,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake.answers = {"가죽자켓": risen()}
    monkeypatch.setattr(router, "GRAPH_LIMIT", 2)

    codes = [client.get("/api/trends/가죽 재킷/graph").status_code for _ in range(4)]

    assert codes == [200, 200, 503, 503]
    # 막은 요청은 보내지 않았으니 세지 않는다
    assert session.scalars(select(DatalabCalls.count)).one() == len(fake.asked) == 2
    assert batch.run(session, [JACKET]) == 1  # 하루 배치는 막지 않는다
    # 배치가 보낸 것도 같은 줄에 센다
    session.expire_all()
    assert session.scalars(select(DatalabCalls.count)).one() == len(fake.asked) == 3

    monkeypatch.setattr(datalab, "today", lambda: TODAY + datalab.DAY)
    assert client.get("/api/trends/가죽 재킷/graph").status_code == 200


@pytest.mark.parametrize(
    ("limit", "statuses", "code", "sent"),
    [
        (2, [429, 200], 200, 2),
        (2, [429, 429], 503, 2),
        (1, [429, 200], 503, 1),  # 다시 물을 몫이 없으면 다시 묻지 않는다
        (1, [200], 200, 1),
    ],
)
def test_다시_묻는_것도_한도에_넣는다(
    session: Session,
    client: TestClient,
    fake: FakeDatalab,
    monkeypatch: pytest.MonkeyPatch,
    limit: int,
    statuses: list[int],
    code: int,
    sent: int,
) -> None:
    left = iter(statuses)

    def send(body: dict[str, Any]) -> tuple[int, Any]:
        fake.answers = {"가죽자켓": risen() if next(left) == 200 else 429}
        return fake.send(body)

    monkeypatch.setattr(datalab, "send", send)
    monkeypatch.setattr(router, "GRAPH_LIMIT", limit)

    assert client.get("/api/trends/가죽 재킷/graph").status_code == code
    assert session.scalars(select(DatalabCalls.count)).one() == len(fake.asked) == sent


def test_남은_한_번을_여럿이_동시에_써도_한_번만_보낸다(
    session: Session,
    client: TestClient,
    fake: FakeDatalab,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake.answers = {"가죽자켓": risen()}
    monkeypatch.setattr(router, "GRAPH_LIMIT", 1)

    with ThreadPoolExecutor(8) as pool:
        asked = [
            pool.submit(client.get, "/api/trends/가죽 재킷/graph") for _ in range(8)
        ]
        codes = sorted(a.result().status_code for a in asked)

    assert codes == [200] + [503] * 7
    assert session.scalars(select(DatalabCalls.count)).one() == len(fake.asked) == 1


def test_배치도_다시_물은_것까지_센다(session: Session, fake: FakeDatalab) -> None:
    fake.answers = {"롱코트": 429, "가죽자켓": risen()}

    assert batch.run(session, [COAT, JACKET]) == 1
    assert session.scalars(select(DatalabCalls.count)).one() == len(fake.asked) == 3


def test_한도에_걸리면_한_번만_다시_묻는다(fake: FakeDatalab) -> None:
    fake.answers = {"가죽자켓": 429}
    with pytest.raises(datalab.Unavailable):
        datalab.weekly(JACKET.words, TODAY)
    assert len(fake.asked) == 2


@pytest.mark.parametrize("weekday", range(7))
def test_주가_무슨_요일에_시작해도_끝난_주만_쓴다(weekday: int) -> None:
    first = date(2026, 11, 2) + timedelta(days=weekday)
    points = {first + timedelta(weeks=i): 1.0 for i in range(9)}

    series = datalab.whole_weeks(points, TODAY - timedelta(days=1))

    assert series.weeks[-1] + timedelta(days=6) <= TODAY - timedelta(days=1)
    assert series.weeks[-1] + timedelta(days=13) > TODAY - timedelta(days=1)


def test_응답에서_빠진_주는_0으로_채운다() -> None:
    points = {LAST: 5.0, LAST - timedelta(weeks=3): 100.0}

    series = datalab.whole_weeks(points, TODAY)

    assert series.values == [100.0, 0.0, 0.0, 5.0]


def test_키워드_하나씩_2016년부터_묻는다(fake: FakeDatalab) -> None:
    fake.answers = {"롱코트": flat()}
    datalab.weekly(COAT.words, TODAY)

    assert fake.asked == [
        {
            "startDate": "2016-01-01",
            "endDate": "2026-12-24",
            "timeUnit": "week",
            "keywordGroups": [
                {"groupName": "롱코트", "keywords": ["롱코트", "울 롱코트"]}
            ],
        }
    ]


def test_키워드_목록을_읽을_수_있다() -> None:
    assert load(PATH)


def test_유행이_하나도_없어도_마지막으로_판정한_때는_나온다(
    session: Session, client: TestClient, fake: FakeDatalab
) -> None:
    assert client.get("/api/trends").json() == {
        "items": [],
        "photos": [],
        "judged_at": None,
    }
    fake.answers = {"롱코트": flat()}

    batch.run(session, [COAT])

    found = client.get("/api/trends").json()
    assert found["items"] == []
    assert found["judged_at"] is not None


def test_이름에_검색어가_든_상품이_함께_나온다(
    session: Session, client: TestClient, fake: FakeDatalab
) -> None:
    for name in ("무광 레더 자켓", "가죽재킷 (블랙)", "가죽 블랙 재킷", "가죽 벨트"):
        session.add(
            Product(
                kind=ProductKind.REAL,
                name=name,
                attributes=Attributes(category=Category.OUTER),
            )
        )
    session.commit()
    fake.answers = {"가죽자켓": risen()}
    batch.run(session, [JACKET])

    found = listed(client)["가죽 재킷"]["products"]

    # 띄어쓰기는 무시하고, "가죽 재킷"은 두 말이 모두 있으면 된다
    assert sorted(p["name"] for p in found) == ["가죽 블랙 재킷", "가죽재킷 (블랙)"]


def test_가상_입점사_상품에서_관련_상품이_나온다(
    session: Session,
    client: TestClient,
    fake: FakeDatalab,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sellers, products = build()
    session.add_all(sellers)
    session.flush()
    session.add_all(products)
    session.commit()
    jacket = next(k for k in load(PATH) if k.name == "가죽 재킷")
    monkeypatch.setattr(router, "load", lambda: [jacket])
    fake.answers = {jacket.words[0]: risen()}
    batch.run(session, [jacket])

    found = listed(client)["가죽 재킷"]["products"]

    assert found
    assert all("레더" in p["name"] and "블루종" in p["name"] for p in found)
    # 상품 이름에서 찾는 말은 데이터랩에 묻지 않는다
    assert fake.asked[0]["keywordGroups"][0]["keywords"] == list(jacket.words)


def test_후보에서_트렌드에_올라간_수까지_알려_준다(
    session: Session, fake: FakeDatalab
) -> None:
    fake.answers = {"가죽자켓": risen(), "롱코트": flat()}
    judged = batch.run(session, [COAT, JACKET])

    assert batch.summary(session, 2, judged) == (
        "트렌드 판정: 후보 2개 → 이번에 검색량으로 판정 2개"
        " → 트렌드에 올라간 키워드 1개"
    )

    fake.answers = {}  # 못 받은 날에도 마지막 트렌드는 남는다
    judged = batch.run(session, [COAT, JACKET])

    assert batch.summary(session, 2, judged).endswith(
        "판정 0개 → 트렌드에 올라간 키워드 1개"
    )


def photo_trend(name: str, before: float, now: float, sure: bool) -> PhotoTrend:
    return PhotoTrend(
        name=name,
        share_before=before,
        share_now=now,
        posts=12,
        sure=sure,
        judged_at=datetime(2026, 12, 30, tzinfo=UTC),
    )


def test_사진에서_찾은_유행은_검색도_강한_것부터_나온다(
    session: Session, client: TestClient
) -> None:
    session.add_all(
        [
            photo_trend("터틀넥", 0.01, 0.5, sure=False),
            photo_trend("롱스커트", 0.048, 0.065, sure=True),
            photo_trend("퍼 아우터", 0.0343, 0.0887, sure=True),
        ]
    )
    session.commit()

    body = client.get("/api/trends").json()

    assert [p["name"] for p in body["photos"]] == ["퍼 아우터", "롱스커트", "터틀넥"]
    first = body["photos"][0]
    assert (first["share_before"], first["share_now"]) == (3.4, 8.9)
    assert first["products"] == []
    # 검색량 판정과 섞지 않는다
    assert body["items"] == []
    assert body["judged_at"] is None


def test_사진_유행의_관련_상품은_부위가_같고_다른_옷이_섞이지_않는다(
    session: Session, client: TestClient
) -> None:
    for name, category in (
        ("워싱 레더 자켓", Category.OUTER),
        ("Faux Leather Jacket", Category.OUTER),
        ("레더 숏 패딩 재킷", Category.OUTER),
        ("푸퍼 코트", Category.OUTER),
        ("페이크퍼 코트", Category.OUTER),
        ("힐링 티셔츠", Category.TOP),
        ("스틸레토 힐", Category.SHOES),
    ):
        session.add(
            Product(
                kind=ProductKind.REAL,
                name=name,
                attributes=Attributes(category=category),
            )
        )
    session.add_all(
        photo_trend(name, 0.01, 0.02, sure=True)
        for name in ("가죽 재킷", "퍼 아우터", "힐")
    )
    session.commit()

    photos = client.get("/api/trends").json()["photos"]

    assert {p["name"]: {i["name"] for i in p["products"]} for p in photos} == {
        "가죽 재킷": {"워싱 레더 자켓", "Faux Leather Jacket"},
        "퍼 아우터": {"페이크퍼 코트"},
        "힐": {"스틸레토 힐"},
    }
