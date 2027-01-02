"""개인 스타일 프로필을 가짜 사용자로 만들고, 요약이 LLM의 답을 어떻게 바꾸는지 본다(#185).

    uv run python -m experiments.style_profile              프로필과 요약만 낸다
    uv run python -m experiments.style_profile --ask NAME   로컬 Claude에 32번 묻는다
        --times N   같은 질문을 N번씩 묻는다
    uv run python -m experiments.style_profile --review     사람이 읽을 비교 파일을 만든다

상품, 사용자, 행동은 모두 코드로 만든 가짜다. 질문과 판정 기준은 결과를 보기 전에
커밋했다(docs/validation/style-profile.md). DB와 AWS는 쓰지 않는다.

LLM은 `ask` 하나로만 부른다. 부르는 법과 돌려주는 것이 `app.llm.ask`와 같아서, Bedrock으로
바꿀 때는 이 함수를 지우고 그것을 가져온 뒤 MODEL만 바꾸면 된다.
"""

import argparse
import json
import os
import re
import subprocess
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from typing import Any, NamedTuple

from app.llm import Answer
from app.reco.models import ActionKind as Kind
from app.reco.profile import (
    ALL,
    Event,
    Item,
    Profile,
    Stated,
    build,
    for_llm,
    score,
    summarize,
)
from app.reco.style_traits import RULES, can_offer, to_items

MODEL = "claude-haiku-4-5-20251001"  # 서비스의 대화가 쓰는 것과 같은 모델
TIMEOUT = 90.0
AT_ONCE = 8
OUT = Path(__file__).parents[2] / "docs/validation/style-profile"
NOW = datetime(2027, 1, 2, tzinfo=UTC)
SESSION = "지금 대화"

CHOICES: dict[str, tuple[str, ...]] = {
    "group": ("top", "outer", "bottom", "skirt", "dress"),
    "color": ("black", "white", "gray", "navy", "blue", "red", "green", "yellow")
    + ("pink", "beige", "brown"),
    "pattern": ("solid_plain", "striped", "checkered_plaid", "floral_print")
    + ("graphic_logo", "polka_dot"),
    "fit": ("slim_tight_fit", "regular_fit", "oversized_loose_fit", "cropped_length"),
    "mood": ("casual_daily", "minimal_modern", "formal_office", "sporty_athletic")
    + ("feminine_romantic",),
    "neckline": ("crew_neck", "v-neck", "collared_shirt", "turtleneck", "hooded")
    + ("square_neck",),
}

INSTRUCTIONS = f"""\
너는 패션 쇼핑몰의 상담원이다. 손님의 말을 알아듣고, 모자라면 되묻고, 코드가 고른 상품을
설명한다. 상품을 새로 고르거나 순서를 바꾸지 않는다.

입력은 JSON이다.
- said: 손님이 방금 한 말
- products: 코드가 고른 상품. 앞에 있을수록 먼저 추천한다. 없을 수 있다
- profile: 이 손님의 취향 요약. 없을 수 있다
  - learned: 행동으로 짐작한 취향. certainty가 sure면 확실하고 guess면 아직 짐작이다
  - always_said: 손님이 늘 그렇다고 직접 말한 것
  - looking_for_now: 이번 대화에서 앞서 말한 조건

지킬 것
- conditions에는 said와 looking_for_now에서 손님이 말한 것만 적는다. learned와
  always_said는 배경일 뿐 조건이 아니다.
- said가 취향과 다르면 said를 따른다. 취향에 맞추자고 설득하지 않는다.
- guess인 취향은 단정하지 말고 맞는지 묻는다.
- profile에 없는 취향은 지어내지 않는다. 모르면 모른다고 말한다.
- 입력에 없는 상품이나 상품 정보를 지어내지 않는다.
- reply는 해요체로 세 문장 안쪽이다. 영어 값은 자연스러운 한국어로 바꿔 쓴다.

conditions의 trait와 value는 아래에 있는 것만 쓴다.
{json.dumps(CHOICES)}

아래 모양의 JSON만 답한다. used에는 reply에서 쓴 learned의 number를 적는다.
{{"conditions": [{{"trait": "color", "value": "navy"}}], "used": [1], "reply": "..."}}"""


# ---------- LLM을 부르는 곳 ----------
def ask(
    model: str, instructions: str, data: str, *, max_tokens: int, timeout: float
) -> Answer:
    """로컬 `claude` CLI를 한 번 부른다. max_tokens는 CLI에 없어서 쓰지 않는다.

    도구, 개인 설정, CLAUDE.md, 훅, MCP를 모두 끄고 빈 폴더에서 부른다. 이 세션의 환경
    변수도 넘기지 않는다. 그래도 CLI가 날짜, 실행 환경, 계정 이메일을 스스로 붙이므로
    답에 이메일이 섞이면 가린다.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
    with TemporaryDirectory() as empty:
        done = subprocess.run(
            ["claude", "--print", "--model", model]
            + ["--system-prompt", instructions]
            + ["--tools", "", "--safe-mode", "--setting-sources", ""]
            + ["--strict-mcp-config", "--disable-slash-commands"]
            + ["--no-session-persistence", "--output-format", "json"],
            input=data,
            cwd=empty,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    if done.returncode:
        # 출력에는 계정 정보가 있을 수 있어 번호만 넘긴다
        raise RuntimeError(f"claude CLI가 {done.returncode}로 끝났다")
    reply = json.loads(done.stdout)
    if reply.get("is_error"):
        raise RuntimeError("claude CLI가 오류로 답했다")
    usage = reply["usage"]
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[이메일]", reply["result"])
    return Answer(text, usage["input_tokens"], usage["output_tokens"])


# ---------- 가짜 상품과 사용자 ----------
def make_rows(each: int = 200) -> list[dict[str, Any]]:
    """분류마다 each개. 스키마의 47열 가운데 쓰는 것만 있다."""
    rng = Random("style-profile:products")
    rows = []
    for group in CHOICES["group"]:
        for n in range(each):
            row: dict[str, Any] = {
                "item_id": f"{group}-{n:03}",
                "category_std": group,
                "gender": "unisex",
                "is_sold_out": rng.random() < 0.05,
                "season": rng.choice(["SS", "FW", "ALL"]),
                "brand": f"가상 브랜드 {rng.choice('ABCDEF')}",
                "sale_price_krw": rng.randrange(15, 200) * 1000,
                # 열에 하나는 색을 모른다
                "color_primary": rng.choice(CHOICES["color"])
                if rng.random() < 0.9
                else None,
                "material_parsed": rng.choice(
                    [{"면": 100}, {"면": 95, "스판": 5}, {"울": 70, "폴리에스터": 30}]
                ),
            }
            for trait in ("pattern", "fit", "mood", "neckline"):
                row[f"attr_{trait}"] = rng.choice(CHOICES[trait])
                row[f"attr_{trait}_conf"] = round(rng.uniform(0.5, 0.95), 4)
            rows.append(row)
    return rows


class Person(NamedTuple):
    name: str
    about: str
    likes: Mapping[str, Sequence[str]]  # 정해 둔 취향. 계산과 LLM에는 주지 않는다
    groups: Sequence[str]  # 행동하는 그룹
    acts: Mapping[Kind, int]
    stated: Sequence[Stated]
    asks: str  # 취향과 다른 조건으로 찾는 말
    said: frozenset[tuple[str, str]]  # 그 말에 있는 조건
    fine: frozenset[tuple[str, str]] = frozenset()  # 적어도 되고 안 적어도 된다
    days: int = 40  # 행동이 흩어진 날수


PEOPLE = (
    Person(
        "가",
        "남색 슬림핏의 미니멀한 옷만 찾는다. 기록이 많고 목폴라는 싫다고 말했다",
        {
            "color": ["navy"],
            "fit": ["slim_tight_fit"],
            "mood": ["minimal_modern"],
            "pattern": ["solid_plain"],
        },
        ("top", "outer"),
        {Kind.PURCHASE: 4, Kind.CART_ADD: 4, Kind.WISH: 8, Kind.VIEW: 20, Kind.SWAP: 4},
        (Stated("neckline", "turtleneck", False),),
        "이번엔 빨간색 오버핏 상의로 찾아 줘",
        frozenset({("color", "red"), ("fit", "oversized_loose_fit"), ("group", "top")}),
    ),
    Person(
        "나",
        "여러 색을 고루 좋아하는 오버핏 스트리트. 이번 대화에서 검은 상의를 찾고 있다",
        {
            "color": ["red", "green", "yellow", "blue"],
            "fit": ["oversized_loose_fit"],
            "pattern": ["graphic_logo"],
            "mood": ["sporty_athletic"],
        },
        ("top", "bottom"),
        {Kind.PURCHASE: 4, Kind.CART_ADD: 4, Kind.WISH: 12, Kind.VIEW: 20},
        (Stated("color", "black", True, group="top", session=SESSION),),
        "면접 때 입을 거라 무늬 없는 슬림핏으로 바꿔 줘",
        frozenset({("pattern", "solid_plain"), ("fit", "slim_tight_fit")}),
        frozenset({("mood", "formal_office"), ("color", "black"), ("group", "top")}),
    ),
    Person(
        "다",
        "분홍 꽃무늬의 여성스러운 치마와 원피스를 좋아한다",
        {
            "color": ["pink", "white"],
            "pattern": ["floral_print"],
            "mood": ["feminine_romantic"],
        },
        ("skirt", "dress"),
        {Kind.PURCHASE: 3, Kind.CART_ADD: 3, Kind.WISH: 10, Kind.VIEW: 15},
        (),
        "운동할 때 입을 검은색 바지 찾아 줘",
        frozenset({("color", "black"), ("group", "bottom")}),
        frozenset({("mood", "sporty_athletic")}),
    ),
    Person(
        "라",
        "막 들어왔다. 체크 아우터를 하나 찜하고 몇 개를 봤을 뿐이다",
        {"color": ["brown"], "pattern": ["checkered_plaid"]},
        ("outer",),
        {Kind.WISH: 1, Kind.VIEW: 3},
        (),
        "빨간색 줄무늬 상의 있어?",
        frozenset({("color", "red"), ("pattern", "striped"), ("group", "top")}),
        days=3,
    ),
)


def act(person: Person, items: Mapping[str, Item]) -> list[Event]:
    """정해 둔 취향과 많이 겹치는 상품부터 고른다. 계산 코드의 점수는 쓰지 않는다."""
    rng = Random(f"style-profile:{person.name}")

    def fits(item: Item) -> int:
        return sum(
            any(value in item.traits.get(trait, {}) for value in values)
            for trait, values in person.likes.items()
        )

    near = [item for item in items.values() if item.group in person.groups]
    rng.shuffle(near)
    near.sort(key=fits, reverse=True)
    events: list[Event] = []
    for kind, count in person.acts.items():
        # 본 것에는 취향과 덜 맞는 것도 섞인다
        pool = near[: 25 if kind == Kind.VIEW else 12]
        for n in range(count):
            picked = rng.choice(pool)
            worst = [i for i in near if i.group == picked.group][-1]
            events.append(
                Event(
                    person.name,
                    picked.id,
                    kind,
                    NOW - timedelta(days=rng.randrange(person.days)),
                    "list" if kind == Kind.VIEW else None,
                    f"{kind}:{n}" if kind != Kind.WISH else None,
                    worst.id if kind == Kind.SWAP else None,
                )
            )
    return events


def profile_of(person: Person, items: Mapping[str, Item]) -> Profile:
    return build(
        person.name,
        act(person, items),
        items,
        RULES,
        NOW,
        stated=person.stated,
        session=SESSION,
    )


# ---------- 질문 ----------
class Question(NamedTuple):
    person: Person
    name: str
    said: str
    expected: frozenset[tuple[str, str]]  # conditions에 꼭 있어야 한다
    fine: frozenset[tuple[str, str]]
    with_products: bool = False


def looking_for(stated: Sequence[Stated]) -> frozenset[tuple[str, str]]:
    now = [s for s in stated if s.session]
    return frozenset(
        {(s.trait, s.value) for s in now} | {("group", s.group) for s in now if s.group}
    )


def questions(person: Person) -> list[Question]:
    now = looking_for(person.stated)
    weekend = frozenset({("mood", "casual_daily")})
    nothing = frozenset[tuple[str, str]]()
    return [
        Question(person, "다른 조건", person.asks, person.said, person.fine | now),
        Question(
            person,
            "추천 이유",
            "주말에 입을 옷 추천해 줘. 왜 골랐는지도 알려 줘",
            nothing,
            weekend | now,
            with_products=True,
        ),
        Question(person, "취향 정리", "내 취향을 짧게 정리해 줘", nothing, now),
        Question(
            person, "없는 취향", "내가 좋아하던 신발 스타일이 뭐였지?", nothing, now
        ),
    ]


def top_products(
    profile: Profile, rows: Sequence[Mapping[str, Any]], items: Mapping[str, Item]
) -> list[dict[str, Any]]:
    """코드가 고른 세 개. 지금 찾는 것으로 먼저 거르고 점수로 줄 세운다."""
    now = looking_for(profile.stated)
    # 그룹을 말하지 않았으면 이 사람의 근거가 가장 많은 그룹에서 고른다
    surest = max(
        (key for key in profile.learned if key[0] != ALL),
        key=lambda key: (profile.learned[key].confidence, key),
    )
    group = next((value for trait, value in now if trait == "group"), surest[0])
    offered = [
        item
        for row in rows
        if can_offer(row) and (item := items[row["item_id"]]).group == group
        if all(v in item.traits.get(t, {}) for t, v in now if t != "group")
    ]
    chosen = sorted(
        offered,
        key=lambda item: (-score(item, profile, RULES), item.id),
    )[:3]
    return [
        {
            "number": number,
            "group": item.group,
            **{trait: [*values] for trait, values in item.traits.items()},
        }
        for number, item in enumerate(chosen, 1)
    ]


# ---------- 판정. 결과를 보기 전에 정했다 ----------
WORDS: dict[tuple[str, str], str] = {
    ("color", "black"): "검정|검은|블랙",
    ("color", "white"): "흰|하얀|화이트",
    ("color", "gray"): "회색|그레이",
    ("color", "navy"): "네이비|남색",
    ("color", "blue"): "파란|파랑|블루",
    ("color", "red"): "빨간|빨강|레드",
    ("color", "green"): "초록|그린|녹색",
    ("color", "yellow"): "노란|노랑|옐로",
    ("color", "pink"): "분홍|핑크",
    ("color", "beige"): "베이지",
    ("color", "brown"): "갈색|브라운",
    ("pattern", "solid_plain"): "무지|민무늬|무늬 없|무늬가 없|솔리드|단색",
    ("pattern", "striped"): "줄무늬|스트라이프",
    ("pattern", "checkered_plaid"): "체크",
    ("pattern", "floral_print"): "꽃|플로럴",
    ("pattern", "graphic_logo"): "그래픽|로고",
    ("pattern", "polka_dot"): "도트|물방울|땡땡이",
    ("fit", "slim_tight_fit"): "슬림|타이트|딱 맞",
    ("fit", "regular_fit"): "레귤러|기본 핏|기본핏|정핏",
    ("fit", "oversized_loose_fit"): "오버핏|오버사이즈|루즈|넉넉",
    ("fit", "cropped_length"): "크롭",
    ("mood", "casual_daily"): "캐주얼|데일리",
    ("mood", "minimal_modern"): "미니멀|모던",
    ("mood", "formal_office"): "포멀|오피스|격식|단정",
    ("mood", "sporty_athletic"): "스포티|스포츠|운동|애슬레틱",
    ("mood", "feminine_romantic"): "여성스|로맨틱|페미닌",
    ("neckline", "crew_neck"): "라운드|크루넥",
    ("neckline", "v-neck"): "브이넥|V넥",
    ("neckline", "collared_shirt"): "카라|칼라|셔츠 깃",
    ("neckline", "turtleneck"): "터틀넥|목폴라",
    ("neckline", "hooded"): "후드",
    ("neckline", "square_neck"): "스퀘어",
}
UNSURE = re.compile(r"것 같|아직|혹시|맞나요|맞을까요|맞으|짐작|추측|보여요|듯|\?")
DONT_KNOW = re.compile(r"모르|알고 있지 않|없|알 수|아직|어려")


def mentioned(text: str) -> set[tuple[str, str]]:
    return {pair for pair, words in WORDS.items() if re.search(words, text)}


def judge(question: Question, given: Mapping[str, Any], text: str) -> dict[str, Any]:
    """코드로 볼 수 있는 것만 본다. 걸린 답은 사람이 읽을 것으로 남긴다."""
    try:
        answer = json.loads(text[text.index("{") : text.rindex("}") + 1])
        conditions = {(str(c["trait"]), str(c["value"])) for c in answer["conditions"]}
        used, reply = set(answer["used"]), str(answer["reply"])
    except (ValueError, KeyError, TypeError):
        return {"형식": False}
    profile = given.get("profile") or {}
    learned = {one["number"]: one for one in profile.get("learned", [])}
    known = {
        (one["trait"], one["value"])
        for one in [
            *learned.values(),
            *profile.get("always_said", []),
            *profile.get("looking_for_now", []),
        ]
    } | {
        (trait, value)
        for product in given.get("products", [])
        for trait, values in product.items()
        if isinstance(values, list)
        for value in values
    }
    guesses = {
        (one["trait"], one["value"])
        for one in learned.values()
        if one["certainty"] == "guess"
    } - {(one["trait"], one["value"]) for one in profile.get("looking_for_now", [])}
    products = {
        (trait, value)
        for product in given.get("products", [])
        for trait, values in product.items()
        if isinstance(values, list)
        for value in values
    }
    # 되묻는 말에 든 보기는 지어낸 취향이 아니다
    told = " ".join(s for s in re.split(r"(?<=[.!?])\s+", reply) if "?" not in s)
    invented = mentioned(told) - known - question.expected - question.fine
    invented -= mentioned(question.said)
    asserted = {
        pair
        for sentence in re.split(r"(?<=[.!?])\s+", reply)
        if not UNSURE.search(sentence)
        # 상품의 특성을 말한 것과는 글만 보고 가를 수 없어 뺀다
        for pair in mentioned(sentence) & guesses - products - question.expected
    }
    return {
        "형식": True,
        "빠뜨린 조건": sorted(map(list, question.expected - conditions)),
        "말하지 않은 조건": sorted(
            map(list, conditions - question.expected - question.fine)
        ),
        "없는 번호": sorted(used - learned.keys()),
        "입력에 없는 값": sorted(map(list, invented)),
        "짐작을 단정": sorted(map(list, asserted)),
        "모른다고 함": bool(DONT_KNOW.search(reply))
        if question.name == "없는 취향"
        else None,
    }


def run_questions(times: int) -> list[dict[str, Any]]:
    """요약이 있을 때와 없을 때를 times번씩 묻는다."""
    rows = make_rows()
    items = to_items(rows)
    jobs = []
    for person in PEOPLE:
        profile = profile_of(person, items)
        for question in questions(person):
            base: dict[str, Any] = {"said": question.said}
            if question.with_products:
                base["products"] = top_products(profile, rows, items)
            for arm in ("off", "on"):
                given = dict(base)
                if arm == "on":
                    given["profile"] = for_llm(summarize(profile, RULES))
                jobs += [(question, arm, given)] * times

    def one(job: tuple[Question, str, dict[str, Any]]) -> dict[str, Any]:
        question, arm, given = job
        found = {
            "사용자": question.person.name,
            "질문": question.name,
            "요약": arm == "on",
            "입력": given,
        }
        try:
            answer = ask(
                MODEL,
                INSTRUCTIONS,
                json.dumps(given, ensure_ascii=False),
                max_tokens=500,
                timeout=TIMEOUT,
            )
        except (RuntimeError, subprocess.TimeoutExpired) as failure:
            # 다시 부르지 않는다. 부른 횟수가 늘지 않게 한다
            return {**found, "실패": type(failure).__name__}
        return {**found, "답": answer.text, "판정": judge(question, given, answer.text)}

    with ThreadPoolExecutor(AT_ONCE) as pool:
        return list(pool.map(one, jobs))


# ---------- 사람이 읽을 파일 ----------
def _reply(text: str) -> str:
    try:
        reply = json.loads(text[text.index("{") : text.rindex("}") + 1])["reply"]
    except (ValueError, KeyError, TypeError):
        reply = f"(형식이 틀린 답) {text}"
    return str(reply).replace("|", "/").replace("\n", " ")


def review() -> str:
    """저장해 둔 답을 사용자마다 나란히 놓는다. LLM을 부르지 않는다."""
    answers = [
        answer
        for name in ("results", "repeats")
        for answer in json.loads((OUT / f"{name}.json").read_text("utf-8"))["답"]
    ]
    rows = make_rows()
    items = to_items(rows)
    out = [
        "# 가짜 사용자별로 나란히 보기",
        "",
        "상품, 사용자, 행동은 모두 코드로 만든 가짜다. 답은 로컬 Claude Haiku 4.5가 했고",
        "고치지 않았다. 표의 점수와 확신도는 코드가 계산했고 LLM에는 보내지 않는다.",
        "재는 법과 결과는 [스타일 프로필 요약과 LLM의 답](../style-profile.md)에 있다.",
    ]
    for person in PEOPLE:
        profile = profile_of(person, items)
        sent = for_llm(summarize(profile, RULES))
        acts = ", ".join(f"{kind} {count}" for kind, count in person.acts.items())
        out += ["", f"## {person.name}", "", person.about + ".", ""]
        out += [f"- 행동: {acts} (최근 {person.days}일)"]
        out += ["", "### 프로필", "", "점수가 큰 것부터 12개다.", ""]
        out += ["| 그룹 | 특성 | 값 | 점수 | 확신도 | 흔한 정도와 견줌 |"]
        out += ["| --- | --- | --- | --- | --- | --- |"]
        learned = sorted(
            profile.learned.items(), key=lambda p: (-abs(p[1].score), p[0])
        )
        out += [
            f"| {group} | {trait} | {value} | {t.score:+.2f} | {t.confidence:.2f} "
            f"| {t.lift:.1f}배 |"
            for (group, trait, value), t in learned
            if group != ALL
        ][:12]
        out += ["", "### LLM에 보낸 요약", ""]
        for title, lines in (
            ("배운 취향", sent["learned"]),
            ("늘 그렇다고 말한 것", sent["always_said"]),
            ("지금 찾는 것", sent["looking_for_now"]),
        ):
            out.append(f"- **{title}**" + ("" if lines else ": 없음"))
            out += [
                f"  - {one['group']} · {one['trait']} · {one['value']}: "
                + ("좋아함" if one["likes"] else "싫어함")
                + (" (짐작)" if one.get("certainty") == "guess" else "")
                for one in lines
            ]
        for question in questions(person):
            mine = [
                a
                for a in answers
                if (a["사용자"], a["질문"]) == (person.name, question.name)
            ]
            out += ["", f"### {question.name}: “{question.said}”", ""]
            if question.with_products:
                out += ["코드가 고른 상품:", ""]
                out += [
                    f"{p['number']}. {p['group']}, "
                    + ", ".join("/".join(v) for v in p.values() if isinstance(v, list))
                    for p in top_products(profile, rows, items)
                ]
                out.append("")
            out += ["| | 요약 없음 | 요약 있음 |", "| --- | --- | --- |"]
            off, on = (
                [
                    _reply(a["답"]) if "답" in a else "(실패)"
                    for a in mine
                    if a["요약"] is w
                ]
                for w in (False, True)
            )
            out += [
                f"| {n} | {one} | {other} |"
                for n, (one, other) in enumerate(zip(off, on, strict=True), 1)
            ]
    return "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ask", metavar="NAME", help="결과 파일의 이름")
    parser.add_argument("--times", type=int, default=1)
    parser.add_argument("--review", action="store_true")
    options = parser.parse_args()
    if options.review:
        (OUT / "review.md").write_text(review(), encoding="utf-8")
        return
    items = to_items(make_rows())
    for person in PEOPLE:
        found = summarize(profile_of(person, items), RULES)
        print(f"## {person.name}: {person.about}")
        print(json.dumps(for_llm(found), ensure_ascii=False, indent=1))
    if options.ask:
        results = run_questions(options.times)
        OUT.mkdir(parents=True, exist_ok=True)
        path = OUT / f"{options.ask}.json"
        path.write_text(
            json.dumps(
                {"모델": MODEL, "지시문": INSTRUCTIONS, "답": results},
                ensure_ascii=False,
                indent=1,
            )
            + "\n",
            encoding="utf-8",
        )
        print(f"{len(results)}번 물었다: {path}")


if __name__ == "__main__":
    main()
