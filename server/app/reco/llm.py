"""LLM이 후보의 순서와 이유를 정하는 곳(ADR-0004). 진짜 모델은 `ask` 하나만 바꿔 끼운다.

지금은 외부 API를 부르지 않는 예시다. 취향과 겹치는 값을 세어 줄 세울 뿐이라, 이 순서는
기록만 하고 화면에는 쓰지 않는다(home.py).

- 상품은 번호로만 보내고 번호로만 받는다. 후보에 없는 번호는 버린다. 그래서 없는 상품이
  나올 수 없다.
- 이유도 근거의 번호로만 받는다. 문장은 화면이 만든다(web/src/evidence.ts). LLM이 쓴
  글은 어디에도 보이지 않는다.
- 보내는 것은 상품 속성과 행동의 종류뿐이다. 회원 ID, 이름, 이메일, 치수, 때는 보내지
  않는다. 상품 이름과 설명도 보내지 않아서, 거기 적힌 말이 지시로 읽힐 일이 없다.
- 목록 앞쪽에 쏠리지 않게 후보를 섞어 넣는다.
"""

import json
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from queue import Empty, Queue
from random import Random
from threading import Thread
from typing import Any, NamedTuple

from pydantic import BaseModel

logger = logging.getLogger(__name__)

# 모델이나 INSTRUCTIONS를 바꾸면 이 이름도 바꾼다. 기록(home_orders)을 이 이름으로 가른다
NAME = "sample-1"
TIMEOUT = 30.0  # 초. 재지 않고 정한 시작값이다

INSTRUCTIONS = """\
너는 패션 쇼핑몰의 추천 순서를 정한다. 입력은 한 사람의 행동(evidence)과 후보 상품
(candidates)이고, 둘 다 번호(number)로 부른다.

- 이 사람이 고른 값(chosen)을 가진 상품을 앞에, 버린 값(dropped)을 가진 상품을 뒤에 둔다.
- 행동은 같은 칸(slot)의 상품에만 쓴다. strength가 클수록 강한 행동이다.
- like_owned는 이미 산 옷과 비슷한 정도(0~1)다. 클수록 뒤에 둔다.
- popular는 같은 칸에서의 인기(0~1)다. 취향으로 가를 수 없을 때만 쓴다.
- 후보가 적힌 순서에는 뜻이 없다.
- 상품마다 그 자리에 둔 까닭이 된 행동의 번호를 큰 것부터 적는다. 없으면 비운다.

모든 후보를 한 번씩 넣어 아래 모양의 JSON만 답한다.
{"order": [{"candidate": 3, "evidence": [1, 2]}]}"""

Values = dict[str, list[str]]  # 속성 → 값


class Clue(NamedTuple):
    """행동 하나에서 배운 것."""

    action: str  # wish, swap, ...
    slot: str
    strength: float
    chosen: Values
    dropped: Values


class Candidate(NamedTuple):
    slot: str
    attributes: Values
    popular: float
    like_owned: float


@dataclass
class Meter:
    """쓴 토큰과 돈. 부르고 나서 실패해도 남도록 돌려주지 않고 여기에 더한다."""

    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal(0)


@dataclass
class Reply:
    text: str
    sample: bool


class Choice(NamedTuple):
    candidate: int  # 넘긴 후보에서의 자리(0부터)
    clues: list[int]  # 넘긴 행동에서의 자리(0부터)


@dataclass
class Answer:
    choices: list[Choice] = field(default_factory=list)  # 실패하면 비어 있다
    sample: bool = False
    error: str | None = None
    meter: Meter = field(default_factory=Meter)
    duration_ms: int = 0


class _Pick(BaseModel):
    candidate: int
    evidence: list[int] = []


class _Order(BaseModel):
    order: list[_Pick]


def ask(instructions: str, data: str, meter: Meter) -> Reply:
    """예시. 고른 값과 겹치면 더하고 버린 값과 겹치면 뺀다. 같으면 인기, 받은 순서다."""
    given = json.loads(data)

    def fit(candidate: dict[str, Any], clue: dict[str, Any]) -> float:
        def same(values: dict[str, list[str]]) -> int:
            return sum(
                value in candidate["attributes"].get(name, ())
                for name, found in values.items()
                for value in found
            )

        if candidate["slot"] != clue["slot"]:
            return 0.0
        amount: float = clue["strength"]
        return amount * (same(clue["chosen"]) - same(clue["dropped"]))

    lines = []
    for candidate in given["candidates"]:
        fits = {clue["number"]: fit(candidate, clue) for clue in given["evidence"]}
        rank = (-(sum(fits.values()) - candidate["like_owned"]), -candidate["popular"])
        why = [n for n in sorted(fits, key=lambda n: -fits[n]) if fits[n] > 0]
        lines.append((rank, {"candidate": candidate["number"], "evidence": why}))
    lines.sort(key=lambda line: line[0])
    return Reply(json.dumps({"order": [pick for _, pick in lines]}), sample=True)


def arrange(
    candidates: Sequence[Candidate], clues: Sequence[Clue], rng: Random
) -> Answer:
    """한 번 물어본다. 늦거나 틀린 답이면 예외 없이 error만 채운다."""
    shown = rng.sample(range(len(candidates)), len(candidates))
    data = json.dumps(
        {
            "evidence": [
                {"number": number, **clue._asdict()}
                for number, clue in enumerate(clues, 1)
            ],
            "candidates": [
                {"number": number, **candidates[place]._asdict()}
                for number, place in enumerate(shown, 1)
            ],
        }
    )
    answer = Answer()
    started = time.perf_counter()
    try:
        reply = _in_time(data, answer.meter)
        answer.sample = reply.sample
        answer.choices = _read(reply.text, shown, len(clues))
    except Exception as failure:
        logger.exception("순서 정하기 실패")
        answer.error = repr(failure)[:1000]
    answer.duration_ms = round((time.perf_counter() - started) * 1000)
    return answer


def _in_time(data: str, meter: Meter) -> Reply:
    """TIMEOUT 안에 답이 없으면 기다리지 않는다. 늦은 답은 버린다."""
    done: Queue[Reply | Exception] = Queue(1)

    def run() -> None:
        try:
            done.put(ask(INSTRUCTIONS, data, meter))
        except Exception as failure:  # noqa: BLE001  기다리는 쪽에서 다시 낸다
            done.put(failure)

    # daemon이라야 답이 끝내 오지 않아도 배치가 끝난다
    Thread(target=run, daemon=True).start()
    try:
        found = done.get(timeout=TIMEOUT)
    except Empty:
        raise TimeoutError(f"{TIMEOUT}초 안에 답이 없음") from None
    if isinstance(found, Exception):
        raise found
    return found


def _read(text: str, shown: Sequence[int], clues: int) -> list[Choice]:
    """후보에 있는 번호만 처음 나온 것 하나씩 남긴다. 하나도 없으면 실패다."""
    choices: dict[int, Choice] = {}
    for pick in _Order.model_validate_json(text).order:
        if 1 <= pick.candidate <= len(shown):
            place = shown[pick.candidate - 1]
            known = [n - 1 for n in dict.fromkeys(pick.evidence) if 1 <= n <= clues]
            choices.setdefault(place, Choice(place, known))
    if not choices:
        raise ValueError("답에 후보가 없음")
    return list(choices.values())
