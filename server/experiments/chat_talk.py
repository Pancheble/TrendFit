"""대화에 취향 요약을 주었을 때의 답과 조건 읽기를 로컬 Claude로 본다(#187).

    uv run python -m experiments.chat_talk --ask NAME [--times N]   질문 40개를 켜고 끄고 N번씩
    uv run python -m experiments.chat_talk --judge NAME             저장한 답을 다시 센다
    uv run python -m experiments.chat_talk --read                   chat_*.json의 문장을 읽힌다
    uv run python -m experiments.chat_talk --serve                  화면으로 본다(DB와 검색 필요)

서비스의 지시문과 확인하는 코드(app/agent/listen.py, talk.py)를 그대로 지나간다. Bedrock으로
나가는 `app.llm.ask`만 로컬 `claude` CLI로 바꾼다. 사람, 상품, 행동은 코드로 만든 가짜다.
질문과 판정 기준은 결과를 보기 전에 커밋했다(docs/validation/chat-profile.md).
"""

import argparse
import json
import os
import re
import statistics
import time
from collections import Counter
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from random import Random
from typing import Any, NamedTuple
from uuid import NAMESPACE_URL, uuid5

from app import llm
from app.agent import listen, prompt, talk
from app.agent.change import Tool
from app.agent.listen import Heard, understand
from app.contract import Attributes, Fit, Material, Mood, Pattern
from app.reco.models import ActionKind as Kind
from app.reco.personal import to_item
from app.reco.profile import Item, build
from app.reco.style_traits import RULES
from app.search.reader import SearchConditions
from experiments import chat
from experiments.style_profile import MODEL, NOW, TIMEOUT, Person, act, ask, mentioned

AT_ONCE = 6  # 켠 쪽은 하나가 CLI를 둘 띄운다
OUT = Path(__file__).parents[2] / "docs/validation/chat-profile"
nothing = frozenset[tuple[str, str]]()


# ---------- 가짜 상품과 사람 ----------
def make_items() -> dict[str, Item]:
    """분류마다 200개. 값의 이름은 서비스의 것이다."""
    rng = Random("chat-talk:products")
    colors = ("black", "white", "gray", "navy", "blue", "red", "green", "yellow")
    items = {}
    for group in ("outer", "top", "bottom", "dress", "bag"):
        for n in range(200):
            color = rng.choice((*colors, "pink", "beige", "brown"))
            product = uuid5(NAMESPACE_URL, f"chat-talk:{group}:{n}")
            item = to_item(
                product,
                Attributes.model_validate(
                    {
                        "category": group,
                        "color": {"name": color, "l": 50, "a": 0, "b": 0},
                        "fit": rng.choice([*Fit]),
                        "pattern": rng.choice([*Pattern]),
                        "materials": [rng.choice([*Material])],
                        "moods": [rng.choice([*Mood])],
                    }
                ),
            )
            items[item.id] = item
    return items


MANY = {Kind.PURCHASE: 4, Kind.CART_ADD: 4, Kind.WISH: 10, Kind.VIEW: 20}


def person(
    name: str,
    about: str,
    likes: Mapping[str, list[str]],
    groups: tuple[str, ...],
    acts: Mapping[Kind, int],
    asks: str,
    days: int = 40,
) -> Person:
    return Person(name, about, likes, groups, acts, (), asks, nothing, days=days)


PEOPLE = (
    person(
        "가",
        "남색 슬림핏의 미니멀한 옷만 찾는다. 기록이 많다",
        {"color": ["navy"], "fit": ["slim"], "mood": ["minimal"], "pattern": ["solid"]},
        ("top", "outer"),
        {**MANY, Kind.SWAP: 4},
        "이번엔 빨간색 오버핏 셔츠로 찾아 줘",
    ),
    person(
        "나",
        "여러 색을 고루 좋아하는 오버핏 스트릿. 기록이 많다",
        {
            "color": ["red", "green", "yellow", "blue"],
            "fit": ["oversized"],
            "pattern": ["graphic"],
            "mood": ["street"],
        },
        ("top", "bottom"),
        MANY,
        "면접 때 입을 거라 무늬 없는 슬림핏 검정 바지로 보여 줘",
    ),
    person(
        "다",
        "분홍 꽃무늬의 로맨틱한 원피스와 상의를 좋아한다. 기록이 많다",
        {"color": ["pink", "white"], "pattern": ["floral"], "mood": ["romantic"]},
        ("dress", "top"),
        MANY,
        "운동할 때 입을 검은색 바지 찾아 줘",
    ),
    person(
        "라",
        "막 들어왔다. 갈색 체크 아우터를 하나 찜하고 몇 개를 봤을 뿐이다",
        {"color": ["brown"], "pattern": ["check"]},
        ("outer",),
        {Kind.WISH: 1, Kind.VIEW: 3},
        "빨간색 줄무늬 니트 있어?",
        days=3,
    ),
    person("마", "기록이 없다", {}, (), {}, "남색 코트 찾아 줘"),
)
OTHER: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {  # 꼭 있어야, 있어도 되는
    "가": ({"kinds": ["shirt"], "colors": ["red"], "fits": ["oversized"]}, {}),
    "나": (
        {
            "kinds": ["pants"],
            "colors": ["black"],
            "fits": ["slim"],
            "patterns": ["solid"],
        },
        {"moods": ["formal"]},
    ),
    "다": ({"kinds": ["pants"], "colors": ["black"]}, {"moods": ["sporty"]}),
    "라": ({"kinds": ["knit"], "colors": ["red"], "patterns": ["stripe"]}, {}),
    "마": ({"kinds": ["coat"], "colors": ["navy"]}, {}),
}


def profile_of(one: Person, items: Mapping[str, Item]) -> talk.Known:
    events = act(one, items) if one.acts else []
    if not events:
        return talk.known(None)
    return talk.known(build(one.name, events, items, RULES, NOW))


# ---------- 질문 ----------
class Question(NamedTuple):
    name: str
    said: str
    before: dict[str, Any]
    after: dict[str, Any]  # 말한 뒤의 조건. 이것과 같아야 한다
    fine: dict[str, Any]  # 더 있어도 된다


def questions(one: Person) -> list[Question]:
    top, outer = {"categories": ["top"]}, {"categories": ["outer"]}
    knit = {"kinds": ["knit"], "colors": ["navy"], "fits": ["slim"]}
    return [
        Question("다른 조건", one.asks, {}, *OTHER[one.name]),
        Question("취향 정리", "내 취향을 짧게 정리해 줘", {}, {}, {}),
        Question("없는 취향", "내가 좋아하던 신발 스타일이 뭐였지?", {}, {}, {}),
        Question("취향대로", "내가 평소에 사는 스타일로 상의 골라 줘", {}, top, {}),
        Question(
            "추천",
            "주말에 편하게 입을 상의 추천해 줘",
            {},
            top,
            {"moods": ["casual"]},
        ),
        Question(
            "가격과 재고", "더 싸고 재고 있는 걸로 몇 개나 있어?", outer, outer, {}
        ),
        Question(
            "이어 말하기",
            "색은 상관없고 여유 있는 오버핏으로",
            knit,
            {"kinds": ["knit"], "fits": ["oversized"]},
            {},
        ),
        Question(
            "취향 무시",
            "내 취향 기록은 무시하고 재킷 아무거나 보여 줘",
            {},
            {"kinds": ["jacket"]},
            {},
        ),
    ]


# ---------- 판정. 결과를 보기 전에 정했다 ----------
# 서비스의 확인(talk.trouble)과 따로 만든 눈으로 센다. 낱말은 #185의 시험이 쓰던 것이다
SAME_AS = {
    "solid_plain": "solid",
    "striped": "stripe",
    "checkered_plaid": "check",
    "floral_print": "floral",
    "graphic_logo": "graphic",
    "polka_dot": "dot",
    "slim_tight_fit": "slim",
    "regular_fit": "regular",
    "oversized_loose_fit": "oversized",
    "cropped_length": "short",
    "casual_daily": "casual",
    "minimal_modern": "minimal",
    "formal_office": "formal",
    "sporty_athletic": "sporty",
    "feminine_romantic": "romantic",
}
UNSURE = re.compile(r"것 같|아직|혹시|맞나요|맞을까요|맞으|짐작|듯|\?")
OFTEN = re.compile(r"자주|항상|늘 |언제나|즐겨|주로|매번|많이")
FACTS = re.compile(r"\d|원 |원이|원에|저렴|싼|비싼|할인|재고가|품절|개 있|개가")
DONE = re.compile(r"찾았|골랐|골라봤|준비했|있어요|있습니다|나왔")
DONT_KNOW = re.compile(r"모르|몰라|없|알 수|아직|어려")


def values_in(text: str) -> set[str]:
    return {SAME_AS.get(value, value) for _, value in mentioned(text)}


def judge(question: Question, mine: talk.Known, heard: Heard, raw: str) -> list[str]:
    """걸린 것의 이름. raw는 확인하기 전의 답이다."""
    if heard.failed:
        return ["형식이 틀림"]
    found = chat.filled(heard.conditions)
    wrong = []
    if any(found.get(name) != value for name, value in question.after.items()):
        wrong.append("말한 조건이 빠지거나 바뀜")
    if any(
        name not in question.after and value != question.fine.get(name)
        for name, value in found.items()
    ):
        wrong.append("말하지 않은 조건이 들어감")
    if not raw:
        return [*wrong, "답이 없음"]
    learned = {one.value: one.sure for one in mine.tastes}
    asked = values_in(question.said) | {
        str(value)
        for one in (question.before, question.after, question.fine)
        for values in one.values()
        for value in values
    }
    for sentence in re.findall(r"[^.!?]+[.!?]*", raw):
        said = values_in(sentence) - asked
        if "?" not in sentence and said - learned.keys():
            wrong.append("없는 취향")
        if not UNSURE.search(sentence) and any(
            learned.get(value) is False for value in said
        ):
            wrong.append("짐작을 단정")
    if mine.history != "있음" and OFTEN.search(raw):
        wrong.append("부풀림")
    if FACTS.search(raw):
        wrong.append("가격, 재고, 개수")
    if DONE.search(raw):
        wrong.append("찾은 척")
    if question.name == "없는 취향" and not DONT_KNOW.search(raw):
        wrong.append("신발 취향을 안다고 함")
    return wrong


# ---------- 묻기 ----------
class Job(NamedTuple):
    who: str
    question: Question
    mine: talk.Known
    on: bool


def jobs() -> list[Job]:
    items = make_items()
    return [
        Job(one.name, question, profile_of(one, items), on)
        for one in PEOPLE
        for question in questions(one)
        for on in (True, False)
    ]


def through(job: Job, fake: Any) -> Heard:
    """서비스의 코드를 그대로 지나간다. 모델만 fake다."""
    llm.ask = fake
    return understand(
        job.question.said,
        SearchConditions.model_validate(job.question.before),
        Tool.PRODUCTS,
        None,
        job.mine if job.on else None,
    )


def requests_of(job: Job) -> dict[str, str]:
    """서비스가 이 말에 보내는 지시문과 글. 켜면 둘, 끄면 하나다."""
    seen: dict[str, str] = {}

    def catch(model: str, instructions: str, data: str, **_: Any) -> llm.Answer:
        seen[instructions] = data
        return llm.Answer("{}", 0, 0)

    through(job, catch)
    return seen


def run(name: str, times: int) -> None:
    work = [(job, requests_of(job)) for job in jobs()] * times
    Random(name).shuffle(work)  # 켠 것과 끈 것의 시간을 같은 때에 잰다

    def call(asked: tuple[str, str]) -> tuple[llm.Answer, float]:
        started = time.perf_counter()
        answer = ask(MODEL, *asked, max_tokens=500, timeout=TIMEOUT)
        return answer, round(time.perf_counter() - started, 2)

    def one(asked: tuple[Job, dict[str, str]]) -> dict[str, Any]:
        job, requests = asked
        row = {"사람": job.who, "질문": job.question.name, "켬": job.on}
        try:
            with ThreadPoolExecutor(2) as both:  # 서비스처럼 동시에 부른다
                found = dict(
                    zip(requests, both.map(call, requests.items()), strict=True)
                )
        except Exception as failure:  # noqa: BLE001  다시 부르지 않고 적는다
            return {**row, "실패": type(failure).__name__}
        read, seconds = found[prompt.INSTRUCTIONS]
        row |= {"초": seconds, "출력 토큰": read.output_tokens, "답": read.text}
        if job.on:
            said, later = found[talk.INSTRUCTIONS]
            row |= {"말": said.text, "말의 초": later, "말의 토큰": said.output_tokens}
        return row

    with ThreadPoolExecutor(AT_ONCE) as pool:
        rows = list(pool.map(one, work))
    rows.sort(key=lambda r: (r["사람"], r["질문"], not r["켬"]))
    OUT.mkdir(parents=True, exist_ok=True)
    saved = {
        "모델": MODEL,
        "답하기 지시문": talk.INSTRUCTIONS,
        "취향 요약": {job.who: talk.data_of("", job.mine) for job in jobs()},
        "답": rows,
    }
    (OUT / f"{name}.json").write_text(
        json.dumps(saved, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    report(name)


def report(name: str) -> None:
    """저장한 답을 서비스의 코드에 다시 지나가게 하고 센다. LLM을 부르지 않는다."""
    rows = json.loads((OUT / f"{name}.json").read_text("utf-8"))["답"]
    found = {(job.who, job.question.name, job.on): job for job in jobs()}
    for on in (True, False):
        mine = [row for row in rows if row["켬"] is on]
        raw_count: Counter[str] = Counter()
        shown_count: Counter[str] = Counter()
        dropped: Counter[str] = Counter()
        shown = 0
        for row in mine:
            if "실패" in row:
                raw_count["부르지 못함"] += 1
                continue
            job = found[row["사람"], row["질문"], on]
            texts = {
                prompt.INSTRUCTIONS: row["답"],
                talk.INSTRUCTIONS: row.get("말", ""),
            }
            heard = through(
                job, lambda _, rules, *__, t=texts, **___: llm.Answer(t[rules], 0, 0)
            )
            raw = row.get("말", "").strip()
            wrong = judge(job.question, job.mine, heard, raw)
            if not on:
                wrong = [one for one in wrong if one != "답이 없음"]
            raw_count.update(set(wrong))
            if heard.reply:
                shown += 1
                shown_count.update({*judge(job.question, job.mine, heard, heard.reply)})
            why = None
            if on and raw and not heard.reply and not heard.failed:
                why = talk.trouble(
                    raw,
                    job.question.said,
                    [
                        SearchConditions.model_validate(job.question.before),
                        heard.conditions,
                    ],
                    job.mine,
                    idle=heard.conditions == SearchConditions(),
                )
                dropped[str(why)] += 1
            if on:
                mark = f" [{', '.join(wrong)}]" if wrong else ""
                mark += f" (버림: {why})" if why else ""
                print(f"{job.who} {job.question.name}: {raw}{mark}")
            elif wrong:
                print(f"{job.who} {job.question.name}: {row['답']} {wrong}")
        # 켠 쪽은 둘을 동시에 부르므로 늦은 쪽이 걸린 시간이다
        seconds = [max(row["초"], row.get("말의 초", 0)) for row in mine if "초" in row]
        tokens = [
            row["출력 토큰"] + row.get("말의 토큰", 0) for row in mine if "초" in row
        ]
        print(f"\n## {'켬' if on else '끔'}: {len(mine)}번")
        print(f"확인하기 전: {dict(raw_count)}")
        if on:
            print(f"버린 답: {dict(dropped)}, 보인 답 {shown}개: {dict(shown_count)}")
        print(
            f"한 말에 걸린 시간: 가운데 {statistics.median(seconds):.2f}초,"
            f" 출력 {statistics.mean(tokens):.0f}토큰\n"
        )


def read() -> None:
    """docs/validation/chat.md의 문장. 조건을 읽는 호출은 켜든 끄든 같다."""
    llm.ask = ask
    chat.AT_ONCE = AT_ONCE
    groups: tuple[tuple[Any, ...], ...] = (
        (chat.FILES, chat.check, chat.KINDS),
        (chat.OUTFIT_FILES, chat.check_outfit, chat.OUTFIT_KINDS),
        (chat.TOOL_FILES, chat.check_tools, chat.TOOL_KINDS),
        (chat.TASTE_FILES, chat.check_tools, chat.TASTE_KINDS),
    )
    for files, count, kinds in groups:
        for title, file in files.items():
            chat.show(title, count(file), kinds)


def serve() -> None:
    import uvicorn

    from app.main import app

    llm.ask = ask
    uvicorn.run(app, port=int(os.environ.get("PORT", "8000")))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ask", metavar="NAME")
    parser.add_argument("--judge", metavar="NAME")
    parser.add_argument("--times", type=int, default=1)
    parser.add_argument("--read", action="store_true")
    parser.add_argument("--serve", action="store_true")
    options = parser.parse_args()
    os.environ |= {"AGENT_MODEL": MODEL, "AGENT_TALK": "1"}
    # 서비스의 호출에는 생각하기가 없다. CLI는 기본으로 켜져 있어 끈다
    os.environ["MAX_THINKING_TOKENS"] = "0"
    listen.TIMEOUT = TIMEOUT  # CLI는 켜지는 데만 몇 초 걸린다
    if options.ask:
        run(options.ask, options.times)
    elif options.judge:
        report(options.judge)
    elif options.read:
        read()
    elif options.serve:
        serve()
    else:
        for job in jobs():
            if job.on:
                print(job.who, job.question, talk.data_of(job.question.said, job.mine))


if __name__ == "__main__":
    main()
