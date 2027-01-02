"""대화하는 LLM에게 취향 요약을 주고 짧은 답을 받는 곳(#187).

`AGENT_TALK`이 1이고 `AGENT_MODEL`이 있을 때만 한다. 꺼져 있으면 LLM에 보내는 것도 화면도
전과 같다. 말을 조건으로 읽는 그 한 번에 답까지 받아서 LLM을 더 부르지 않는다.

답은 상품을 찾기 전에 나온다. 그래서 LLM은 어떤 상품이 나왔는지 모르고, 조건과 개수와
가격은 지금처럼 코드가 화면에 적는다. `trouble`에 걸린 답은 버리고 정해 둔 글만 보인다.
조건을 읽은 것은 그대로 쓴다.
"""

import os
import re
from typing import Any

from app.agent.prompt import INSTRUCTIONS, example
from app.reco.personal import LIP_COLOR, summary_of
from app.reco.profile import Profile, for_llm
from app.search.reader import SearchConditions, by_rules

LONGEST_REPLY = 200  # 글자. 지시문은 100자 안쪽으로 쓰라고 한다
ENOUGH = 5  # 행동한 상품이 이보다 적으면 기록이 적다고 본다. 재지 않고 정한 시작값이다

Sent = dict[str, Any]
NOTHING_KNOWN: Sent = {"history": "none", "learned": []}


def on() -> bool:
    return os.environ.get("AGENT_TALK") == "1"


def background(profile: Profile | None) -> Sent:
    """LLM에 보낼 취향. 누구의 것인지, 어떤 상품에 언제 무엇을 했는지는 없다."""
    if profile is None:
        return NOTHING_KNOWN
    summary, count = summary_of(profile)
    return {
        "history": "some" if count >= ENOUGH else "few",
        "learned": [
            {name: value for name, value in line.items() if name != "number"}
            for line in for_llm(summary)["learned"]
        ],
    }


# ---------- 답 확인하기 ----------
# 특성 → 말에서 읽은 조건의 이름
SAID_AS = {
    "color": "colors",
    LIP_COLOR: "colors",
    "fit": "fits",
    "pattern": "patterns",
    "length": "lengths",
    "material": "materials",
    "mood": "moods",
}
FACTS = re.compile(
    r"\d|[만천]\s*원|가격|할인|세일|재고|품절|저렴|비싼|비싸|값싼|(?<![가-힣])싼|무료|배송"
)
# 아직 찾기 전이라 알 수 없다
DONE = re.compile(r"찾았|골랐|골라\s*봤|골라\s*뒀|준비했|만들었|추천했|담았|주문했")
FOREIGN = re.compile(r"[A-Za-z_]{3,}|[{}<>\[\]]")
OFTEN = re.compile(r"자주|항상|(?<![가-힣])늘(?![가-힣])|언제나|즐겨|주로|매번|많이")
HEDGED = re.compile(r"것 같|거 같|듯|혹시|맞나요|맞을까요|맞으|아직|짐작|\?")
SENTENCE = re.compile(r"[^.!?]+[.!?]*")


def _values(text: str) -> set[tuple[str, str]]:
    return _pairs(by_rules(text).found)


def _pairs(found: dict[str, Any]) -> set[tuple[str, str]]:
    return {
        (name, str(value))
        for name in {*SAID_AS.values()}
        for value in found.get(name, ())
    }


def trouble(
    reply: object, said: str, now: list[SearchConditions], sent: Sent
) -> str | None:
    """보이면 안 되는 까닭. 괜찮으면 null이다. now는 말하기 앞뒤의 조건이다."""
    if not isinstance(reply, str) or not reply.strip():
        return "비었음"
    if len(reply) > LONGEST_REPLY:
        return "김"
    if FOREIGN.search(reply):
        return "한국어가 아님"
    if FACTS.search(reply):
        return "상품 정보"
    if DONE.search(reply):
        return "찾은 척"
    if sent["history"] != "some" and OFTEN.search(reply):
        return "부풀림"
    asked = _values(said).union(*(_pairs(one.model_dump()) for one in now))
    learned = {
        (SAID_AS[one["trait"]], one["value"]): one["certainty"]
        for one in sent["learned"]
    }
    for sentence in SENTENCE.findall(reply):
        for value in _values(sentence) - asked:
            if value not in learned:
                return "없는 취향"
            if learned[value] == "guess" and not HEDGED.search(sentence):
                return "짐작을 단정"
    return None


# ---------- 지시문 ----------
def _known(history: str, *learned: tuple[str, str, str, bool, str]) -> Sent:
    names = ("group", "trait", "value", "likes", "certainty")
    return {
        "history": history,
        "learned": [dict(zip(names, one, strict=True)) for one in learned],
    }


GREEN = ("top", "color", "green", True, "sure")
DOTTED = ("all", "pattern", "dot", True, "guess")
EXAMPLES: list[tuple[str, dict[str, Any], dict[str, Any], Sent]] = [
    (
        "소풍 갈 때 입을 노란 반팔티",
        {},
        {
            "replace": {"kinds": ["tshirt"], "colors": ["yellow"]},
            "unused": ["소풍 갈 때"],
            "reply": "노란 티셔츠로 찾아볼게요. 평소에는 초록색을 좋아하시는데 이번엔 다른 색이네요.",
        },
        _known("some", GREEN, DOTTED),
    ),
    (
        "나 어떤 옷 좋아하는 것 같아?",
        {"kinds": ["tshirt"]},
        {
            "reply": "상의는 초록색을 좋아하세요. 물방울무늬도 좋아하시는 것 같은데 맞나요?"
        },
        _known("some", GREEN, DOTTED),
    ),
    (
        "나 어떤 옷 좋아하는 것 같아?",
        {},
        {
            "reply": "아직 기록이 적어서 잘 몰라요. 혹시 물방울무늬를 좋아하시나요?",
        },
        _known("few", DOTTED),
    ),
    (
        "내가 좋아하는 모자는 어떤 거야?",
        {},
        {"reply": "모자는 아직 기록이 없어서 몰라요. 어떤 모자를 찾으세요?"},
        _known("some", GREEN),
    ),
    (
        "내 스타일에 맞는 반팔티로 골라 봐",
        {},
        {
            "replace": {"kinds": ["tshirt"]},
            "reply": "티셔츠로 찾아볼게요. 좋아하시는 초록색이 있으면 앞에 보여 드릴게요.",
        },
        _known("some", GREEN),
    ),
    (
        "4만 5천 원 밑으로 보고 싶어",
        {"kinds": ["tshirt"]},
        {
            "replace": {"max_price": 45_000},
            "reply": "말씀하신 금액 안에서 다시 찾아볼게요.",
        },
        _known("none"),
    ),
]

TALKING = f"""\
{INSTRUCTIONS}
# reply: 손님에게 하는 말
위의 답에 reply 칸 하나를 더 넣는다. "답의 칸은 …뿐이다"에 reply만 더한 것이고, 나머지 칸을 채우는 법은 위와 똑같다. reply는 화면에 그대로 보인다. tool이 products나 outfit일 때만 쓴다.

입력에 profile이 하나 더 있다. 이 손님의 행동에서 읽은 취향이고 배경일 뿐이다.
- history: 행동 기록의 양. none(없음), few(적음), some(있음)
- learned: 읽어 낸 취향. group은 상품의 종류(all이면 모두), trait와 value는 속성과 값, likes가 false면 피하는 것이다. lip_color는 립의 색이다. certainty가 sure면 확실하고 guess면 아직 짐작이다.

profile이 있어도 다른 칸은 달라지지 않는다.
- learned의 값은 조건이 아니다. said에 없으면 어느 칸에도 넣지 않는다. 취향에 맞춰 달라고 해도 넣지 않는다. 취향에 맞는 상품은 코드가 앞에 둔다.
- 자기 취향을 묻는 말은 아무 조건도 바꾸지 않는다. tool은 하던 일 그대로 두고 unused 없이 reply로만 답한다.

reply를 쓰는 법
- 해요체로 한두 문장, 100자 안쪽. 영어 값은 자연스러운 한국어로 바꾸고 영어와 숫자는 쓰지 않는다.
- 상품을 찾기 전에 하는 말이다. 어떤 상품이 나올지, 있는지, 몇 개인지 모른다. "찾아볼게요"처럼 앞으로 할 일로만 말하고 "찾았어요", "골랐어요", "있어요"라고 하지 않는다.
- 가격, 할인, 재고, 개수는 말하지 않는다. 그런 정보는 화면이 따로 보여 준다. 손님이 물어도 "찾은 상품에서 확인해 주세요"라고만 한다.
- said가 취향과 다르면 said를 따른다. 평소와 다르다고 한 번 짚는 것은 괜찮지만 취향 쪽으로 설득하지 않는다.
- sure는 "좋아하시는"이라고 말해도 된다. guess는 그 문장에서 "좋아하시는 것 같은데 맞나요?"처럼 꼭 묻는다.
- "자주", "주로", "항상", "많이"처럼 횟수를 부풀리는 말은 쓰지 않는다. history가 few면 기록이 적다고 하고, none이면 아직 기록이 없어서 모른다고 한다.
- learned에 없는 취향은 모른다고 한다. 다른 상품의 취향에서 짐작하지 않는다.
- 주문, 결제, 다른 사람의 정보처럼 할 수 없는 일은 여기서 할 수 없다고만 한다.

# reply가 있는 예
{chr(10).join(example(said, before, "products", answer, profile=sent) for said, before, answer, sent in EXAMPLES)}
"""
