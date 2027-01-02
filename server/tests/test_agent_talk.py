"""대화에 개인 스타일 프로필을 쓰기(#187): 상품의 순서, LLM에 보내는 요약, LLM의 답.

Bedrock으로 나가는 자리만 바꿔 끼운다. 진짜 LLM은 부르지 않는다.
"""

import json
import time
from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

import pytest
from botocore.exceptions import ReadTimeoutError
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_agent import chat, filled
from test_agent_llm import MODEL, SAME, Bedrock, bedrock
from test_cart import member
from test_search import item

from app import llm
from app.agent import listen, prompt, talk
from app.agent.listen import Asked
from app.catalog.models import Product
from app.contract import Fit, Material, Mood, Pattern
from app.db import get_engine
from app.reco.log import Slot, Swap, mark_swap, record, record_swap
from app.reco.models import ActionKind, Forgotten
from app.reco.profile import Line
from app.search import index
from app.search.reader import Reply, SearchConditions

__all__ = ["bedrock"]
PANTS = {"categories": ["bottom"]}
COLORS = ("black", "navy", "red", "green")
Shop = dict[str, list[UUID]]


@pytest.fixture
def shop(session: Session, search: None) -> Shop:
    """색마다 바지 열세 벌과 상의 두 벌. 바지가 한 쪽(48개)을 넘는다."""
    made: Shop = {}
    for part, count in (("bottom", 13), ("top", 2)):
        for color in COLORS:
            some = [
                item(f"{color} {part} {n}", part, color=color) for n in range(count)
            ]
            session.add_all(some)
            session.flush()
            made[f"{color} {part}"] = [one.id for one in some]
    session.commit()
    index.run()
    return made


def me(session: Session, name: str) -> tuple[TestClient, UUID]:
    client = member(f"{name}@example.com")
    return client, UUID(client.get("/api/me").json()["id"])


def like(session: Session, user: UUID, *products: UUID) -> None:
    for one in products:
        record(session, user, ActionKind.PURCHASE, one, order_id="1", size="M")
    session.commit()


def order(answer: dict[str, Any]) -> list[str]:
    return [one["id"] for one in answer["products"]["items"]]


def colors(answer: dict[str, Any]) -> list[str]:
    return [one["attributes"]["color"]["name"] for one in answer["products"]["items"]]


def pages(client: TestClient, between: Callable[[], None] = lambda: None) -> list[str]:
    first = chat(client, conditions=PANTS)
    between()
    size = len(order(first))
    rest = chat(client, conditions=PANTS, offset=size, ranked_at=first["ranked_at"])
    assert first["products"]["total"] == rest["products"]["total"] == 52
    return [*order(first), *order(rest)]


# ---------- 상품의 순서 ----------
def test_취향이_다르면_같은_상품이_다른_순서로_나온다(
    client: TestClient, session: Session, shop: Shop
) -> None:
    (navy, navy_id), (red, red_id) = me(session, "navy"), me(session, "red")
    like(session, navy_id, *shop["navy bottom"][:3])
    like(session, red_id, *shop["red bottom"][:3])

    one, other = chat(navy, conditions=PANTS), chat(red, conditions=PANTS)

    assert colors(one)[:13] == ["navy"] * 13
    assert colors(other)[:13] == ["red"] * 13
    assert one["conditions"] == other["conditions"]
    assert set(pages(navy)) == set(pages(red)) == set(pages(client))


def test_로그인하지_않았거나_행동이_없으면_순서가_검색과_같다(
    client: TestClient, session: Session, shop: Shop
) -> None:
    fresh, _ = me(session, "fresh")
    fan, fan_id = me(session, "fan")
    like(session, fan_id, *shop["green bottom"])
    plain = [
        one["id"] for one in client.get("/api/search", params=PANTS).json()["items"]
    ]
    assert order(chat(client, conditions=PANTS)) == plain
    assert order(chat(fresh, conditions=PANTS)) == plain
    assert order(chat(fan, conditions=PANTS)) != plain
    # 검색 화면의 순서는 취향이 있어도 그대로다
    assert [
        one["id"] for one in fan.get("/api/search", params=PANTS).json()["items"]
    ] == plain


def test_그사이에_행동해도_다음_쪽에_겹치거나_빠지는_상품이_없다(
    session: Session, shop: Shop
) -> None:
    client, user = me(session, "me")
    everything = {str(one) for color in COLORS for one in shop[f"{color} bottom"]}

    # 첫 행동이 쪽 사이에 생길 때와, 있던 취향이 바뀔 때
    for color in ("red", "green"):
        found = pages(client, lambda c=color: like(session, user, *shop[f"{c} bottom"]))  # type: ignore[misc]
        assert len(found) == len(set(found)) == 52
        assert set(found) == everything
    assert colors(chat(client, conditions=PANTS))[0] in ("red", "green")


def test_말한_조건에_더_맞는_상품이_취향보다_먼저다(
    session: Session, shop: Shop
) -> None:
    client, user = me(session, "me")
    like(session, user, *shop["navy bottom"])
    wool = item("울 빨간 바지", "bottom", color="red", materials=["wool"])
    session.add(wool)
    session.commit()
    index.run()

    found = chat(client, conditions={**PANTS, "materials": ["wool"]})
    assert colors(found)[:14] == ["red", *["navy"] * 13]
    red = chat(client, conditions={**PANTS, "colors": ["red"]})
    assert set(colors(red)) == {"red"}


def test_분류가_섞이면_분류의_자리는_그대로_두고_같은_분류끼리만_바꾼다(
    client: TestClient, session: Session, shop: Shop
) -> None:
    fan, user = me(session, "me")
    like(session, user, *shop["green top"])
    wanted = {"categories": ["top", "bottom"]}
    plain, mine = chat(client, conditions=wanted), chat(fan, conditions=wanted)

    def parts(answer: dict[str, Any]) -> list[str]:
        return [o["attributes"]["category"] for o in answer["products"]["items"]]

    assert parts(mine) == parts(plain)
    for part in ("top", "bottom"):  # 바지는 기록이 없어 상의에서 빌린다
        mixed = zip(parts(mine), colors(mine), strict=True)
        assert next(color for one, color in mixed if one == part) == "green"


def swapped(session: Session, user: UUID, before: UUID, after: UUID) -> UUID:
    swap = Swap(
        swap_id=uuid4(),
        slot=Slot.BOTTOM,
        before=str(before),
        after=str(after),
        kept={},
    )
    record_swap(session, user, swap)
    session.commit()
    return swap.swap_id


def test_취소하거나_지우거나_이번만인_행동은_순서에_쓰지_않는다(
    client: TestClient, session: Session, shop: Shop
) -> None:
    plain = order(chat(client, conditions=PANTS))
    red, navy = shop["red bottom"][0], shop["navy bottom"][0]

    def undone(user: UUID) -> None:
        record(session, user, ActionKind.WISH, red)
        record(session, user, ActionKind.UNWISH, red)
        for kind in (ActionKind.CART_ADD, ActionKind.CART_REMOVE):
            record(session, user, kind, red, size="M")
        for kind in (ActionKind.PURCHASE, ActionKind.PURCHASE_CANCEL):
            record(session, user, kind, red, order_id="1", size="M")

    def forgotten(user: UUID) -> None:
        like(session, user, red)
        swap = swapped(session, user, navy, red)
        session.add_all(
            Forgotten(user_id=user, source=source)
            for source in (f"product:{red}", f"swap:{swap}")
        )

    def only_now(user: UUID) -> None:
        mark_swap(
            session, user, swapped(session, user, navy, red), ActionKind.ONLY_THIS_TIME
        )

    def awkward(user: UUID) -> None:
        mark_swap(
            session, user, swapped(session, user, navy, red), ActionKind.AWKWARD_REVERT
        )

    # 표시가 없는 칸 바꾸기는 쓴다
    fan, user = me(session, "kept")
    swapped(session, user, navy, red)
    assert order(chat(fan, conditions=PANTS)) != plain

    for act in (undone, forgotten, only_now, awkward):
        fan, user = me(session, act.__name__)
        act(user)
        session.commit()
        assert order(chat(fan, conditions=PANTS)) == plain, act.__name__


def test_장바구니는_사이즈마다_따로_취소한다(session: Session, shop: Shop) -> None:
    client, user = me(session, "me")
    red = shop["red bottom"][0]
    record(session, user, ActionKind.CART_ADD, red, size="M")
    record(session, user, ActionKind.CART_ADD, red, size="L")
    record(session, user, ActionKind.CART_REMOVE, red, size="M")
    session.commit()
    assert colors(chat(client, conditions=PANTS))[0] == "red"


def test_품절이라_바꾼_상품은_싫어한_것으로_세지_않는다(
    session: Session, shop: Shop
) -> None:
    red, navy = shop["red bottom"][0], shop["navy bottom"][0]
    for sold_out in (False, True):
        if sold_out:
            session.get_one(Product, red).sizes[0].stock = 0
            session.commit()
        client, user = me(session, f"m{sold_out}".lower())
        swapped(session, user, red, navy)
        found = pages(client)
        reds = {str(one) for one in shop["red bottom"]}
        assert found[0] in {str(one) for one in shop["navy bottom"]}
        # 싫어했으면 빨간 바지가 모두 맨 뒤로 간다
        assert (set(found[-13:]) == reds) is not sold_out


def test_립을_골라도_옷의_순서는_그대로다(
    client: TestClient, session: Session, shop: Shop
) -> None:
    lip = item("빨간 틴트", "lip", color="red")
    session.add(lip)
    session.commit()
    fan, user = me(session, "me")
    like(session, user, lip.id)
    assert pages(fan) == pages(client)


# ---------- LLM에 보내는 것 ----------
class Talking(Bedrock):
    """조건을 읽는 호출과 답하는 호출에 따로 답한다."""

    def __init__(self) -> None:
        super().__init__()
        self.words: Any = "찾아볼게요."
        self.told: list[dict[str, Any]] = []  # 답하는 호출이 받은 요청

    def converse(self, **request: Any) -> dict[str, Any]:
        if request["system"] != [{"text": talk.INSTRUCTIONS}]:
            return super().converse(**request)
        self.told.append(request)
        if isinstance(self.words, Exception):
            raise self.words
        if callable(self.words):
            self.words()
        return {
            "output": {"message": {"content": [{"text": str(self.words)}]}},
            "usage": {"inputTokens": 10, "outputTokens": 5},
        }

    @property
    def heard(self) -> list[Any]:
        return [json.loads(r["messages"][0]["content"][0]["text"]) for r in self.told]


@pytest.fixture
def talking(monkeypatch: pytest.MonkeyPatch) -> Talking:
    fake = Talking()
    monkeypatch.setenv("AGENT_MODEL", MODEL)
    monkeypatch.setenv("AGENT_TALK", "1")
    monkeypatch.setattr(llm, "_client", lambda timeout: fake)
    return fake


def test_켜지_않으면_기록이_있어도_전과_똑같이_보내고_답이_없다(
    session: Session, shop: Shop, bedrock: Bedrock
) -> None:
    client, user = me(session, "me")
    like(session, user, *shop["navy bottom"])
    found = chat(client, "단정한 걸로", conditions=PANTS)
    assert found["reply"] is None
    assert bedrock.data == [
        {
            "said": "단정한 걸로",
            "conditions": PANTS,
            "tool": "products",
            "budget": None,
        }
    ]
    assert bedrock.requests[0]["system"] == [{"text": prompt.INSTRUCTIONS}]


def test_켜면_취향_요약은_답하는_호출에만_가고_누구인지와_무엇을_했는지는_안_간다(
    session: Session, shop: Shop, talking: Talking
) -> None:
    client, user = me(session, "somebody")
    like(session, user, *shop["navy bottom"][:6])
    talking.words = "하의는 남색을 좋아하세요."

    found = chat(client, "내 취향 정리해 줘", conditions=PANTS)

    assert found["reply"] == "하의는 남색을 좋아하세요."
    assert filled(found["conditions"]) == PANTS
    # 조건을 읽는 쪽은 꺼져 있을 때와 같은 것을 받는다
    assert talking.data == [
        {
            "said": "내 취향 정리해 줘",
            "conditions": PANTS,
            "tool": "products",
            "budget": None,
        }
    ]
    assert talking.heard == [
        {
            "said": "내 취향 정리해 줘",
            "history": "있음",
            "sure": ["하의: 남색 좋아함"],
            "guess": [],
        }
    ]
    sent = json.dumps(
        [*talking.requests, *talking.told], ensure_ascii=False, default=str
    )
    for hidden in (str(user), "somebody", *map(str, shop["navy bottom"]), "purchase"):
        assert hidden not in sent


def test_말_속의_이메일과_전화번호는_답하는_호출에도_가려서_보낸다(
    client: TestClient, shop: Shop, talking: Talking
) -> None:
    chat(client, "me@example.com 010-1234-5678 로 연락해 줘")
    assert talking.heard[0]["said"] == talking.data[0]["said"]
    assert "example.com" not in talking.heard[0]["said"]
    assert "1234" not in talking.heard[0]["said"]


def test_기록이_없거나_적으면_그렇다고_알려_준다(
    client: TestClient, session: Session, shop: Shop, talking: Talking
) -> None:
    chat(client, "안녕")
    fan, user = me(session, "me")
    like(session, user, shop["navy bottom"][0])
    chat(fan, "안녕")
    none, few = talking.heard
    assert (none["history"], none["sure"], none["guess"]) == ("없음", [], [])
    assert (few["history"], few["sure"]) == ("적음", [])
    assert "하의: 남색 좋아함" in few["guess"]


def test_프로필을_읽은_뒤에도_LLM을_기다리는_동안_DB_연결을_놓는다(
    session: Session, shop: Shop, talking: Talking, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, user = me(session, "me")
    like(session, user, *shop["navy bottom"])
    held: list[int] = []

    def ask(asked: Asked) -> Reply:
        held.append(get_engine().pool.checkedout())  # type: ignore[attr-defined]
        return Reply(json.dumps(SAME), sample=False)

    monkeypatch.setattr(listen, "ask", ask)
    chat(client, "안녕")
    assert held == [0]


# ---------- LLM의 답 ----------
def test_보일_수_없거나_늦은_답은_버리고_조건은_읽은_대로_쓴다(
    client: TestClient,
    shop: Shop,
    talking: Talking,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(listen, "TIMEOUT", 0.5)
    talking.answer = {"tool": "products", "replace": {"colors": ["red"]}}
    for words in (
        "비밀 바지가 12개 있어요.",
        "",
        "가" * 201,
        ReadTimeoutError(endpoint_url="bedrock"),
        lambda: time.sleep(1),
    ):
        talking.words = words
        found = chat(client, "빨간 걸로", conditions=PANTS)
        assert (found["reply"], found["failed"]) == (None, False)
        assert set(colors(found)) == {"red"}
    assert "비밀" not in caplog.text


def test_조건을_읽지_못하면_답도_보이지_않는다(
    client: TestClient, shop: Shop, talking: Talking
) -> None:
    for broken in ("네, 찾아볼게요", ReadTimeoutError(endpoint_url="bedrock")):
        talking.answer = broken
        found = chat(client, "빨간 걸로", conditions=PANTS)
        assert (found["reply"], found["failed"]) == (None, True)
        assert found["products"]["total"] == 52


def test_상세와_화장품에서는_LLM의_말을_쓰지_않는다(
    client: TestClient, talking: Talking
) -> None:
    for answer in (
        {"tool": "detail", "detail": {}},
        {"tool": "cosmetics", "cosmetics": [{"op": "reset"}]},
    ):
        talking.answer = answer
        found = chat(client, "이거 어때")
        assert (found["failed"], found["reply"]) == (False, None)


MINE = talk.Known(
    "있음",
    (
        Line("top", "color", "navy", True, True),
        Line(None, "fit", "slim", True, False),
    ),
)


@pytest.mark.parametrize(
    ("reply", "why"),
    [
        ("빨간 바지로 찾아볼게요. 평소엔 남색을 좋아하시네요.", None),
        ("남색을 좋아하세요. 슬림핏도 좋아하시는 것 같은데 맞나요?", None),
        ("신발은 아직 기록이 없어서 몰라요.", None),
        ("슬림핏을 좋아하세요. 맞나요?", "짐작을 단정"),
        ("꽃무늬를 좋아하시네요.", "없는 취향"),
        ("남색 상의를 찾았어요.", "찾은 척"),
        ("좋아하시는 남색에 가까운 것부터 보여 드릴게요.", "순서를 약속함"),
        ("상의로 찾아볼게요. 좋아하시는 남색도 참고할게요.", None),
        ("저렴한 상품으로 찾아볼게요.", "상품 정보"),
        ("3만 원짜리로 찾아볼게요.", "상품 정보"),
        ("재고가 있는 걸로 찾아볼게요.", "상품 정보"),
        ("navy 상의로 찾아볼게요.", "한국어가 아님"),
    ],
)
def test_답에_있으면_안_되는_말을_가려낸다(reply: str, why: str | None) -> None:
    now = [SearchConditions.model_validate({"colors": ["red"]})]
    assert talk.trouble(reply, "바지", now, MINE) == why


def test_조건이_없어_찾지_않으면_찾는다는_말을_버린다(
    client: TestClient, talking: Talking
) -> None:
    talking.words = "상의로 찾아볼게요."
    found = chat(client, "아무거나")
    assert (found["products"], found["reply"]) == (None, None)
    talking.words = "어떤 옷을 찾으세요?"
    assert chat(client, "아무거나")["reply"] == "어떤 옷을 찾으세요?"


def test_기록이_충분해도_횟수를_부풀린_답은_버리고_정해_둔_글만_보인다(
    session: Session, shop: Shop, talking: Talking
) -> None:
    client, user = me(session, "me")
    like(session, user, *shop["navy bottom"][:6])
    talking.words = "자주 고르시는 남색으로 찾아볼게요."
    found = chat(client, "바지", conditions=PANTS)
    assert talking.heard[0]["history"] == "있음"
    assert (found["reply"], found["failed"]) == (None, False)
    for history in ("있음", "적음", "없음"):
        mine = MINE._replace(history=history)
        assert talk.trouble(talking.words, "", [], mine) == "부풀림"


def test_지시문의_예는_모두_검사를_통과한다() -> None:
    for said, mine, reply in talk.EXAMPLES:
        assert talk.trouble(reply, said, [], mine) is None, reply


def test_특성의_모든_값에_사람이_쓰는_말이_있다() -> None:
    enums = {"fit": Fit, "pattern": Pattern, "material": Material, "mood": Mood}
    for trait, values in enums.items():
        assert {*talk.NAMES[trait]} == {*values}, trait
