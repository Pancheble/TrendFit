"""모은 SNS 코디 사진을 읽어 트렌드를 정하고, 사진과 닮은 우리 상품을 DB에 넣는다.

사진은 먼저 experiments/trend_crawl/yearly.py와 yearly_youtube.py로 모은다. server/에서

    aws sso login --profile trendfit-bedrock
    DATABASE_URL=... AWS_PROFILE=trendfit-bedrock uv run --with torch \\
        --with open_clip_torch --with transformers python -m experiments.trend_looks

읽은 결과는 out/yearly/read.jsonl에 남아서, 멈췄다 다시 돌리면 남은 사진만 읽는다.
--dry를 붙이면 판정만 보이고 DB는 고치지 않는다.

trend_looks_posts.jsonl은 2026-12-30에 읽은 결과에서 사진, 주소, 계정, 글, 정확한 날짜와
반응 수를 뺀 것이다. 게시물마다 수집처, 검색어, 올린 달, 표(1~2), 장면별 옷 종류만 있다.
원본은 사람을 알아볼 수 있어 커밋하지 않는다.
이 파일의 옷 종류는 한 번만 읽은 결과라 빠진 것이 많다. 두 번 읽은 결과로 바꿔야 한다.

- 같은 사진: 여러 글에 올라온 같은 사진은 가장 먼저 올라온 글에서만 센다.

- 검색: 데이터랩에 옷 이름만 보내 작년 같은 주와 견준다. 키(DATALAB_CLIENT_ID,
  DATALAB_CLIENT_SECRET)가 없으면 확신을 나누지 않는다. 받은 검색량은 남기지 않는다.
- 옷 읽기: Bedrock의 Nova 2 Lite로 두 번 읽어 겹치는 것만 센다. 사진만 보내고 글과 쓴 사람은 보내지 않는다.
- 상품 찾기: 사진에서 부위를 나누고(segformer_b2_clothes) 부위마다 모양(Marqo-FashionSigLIP),
  색, 읽은 옷 이름을 함께 견준다. 처음 보는 사진 14장에서 부위를 나누지 않은 것보다
  조금 나았다(사진과 닮은 정도 7.1 대 6.5, 10점 만점).
- 유행하는 옷: 상품 사진과 이름을 Nova가 보고 그 옷이 맞는 것만 넣는다. FashionSigLIP만 쓰면
  무릎길이 치마를 미니스커트로 본다(고른 42개 중 Nova도 미니라고 한 것은 15개).
- FashionSigLIP은 Apache 2.0이다. segformer_b2_clothes의 이용 조건은 "other"라 상업적으로
  써도 되는지 확인하지 못했다. 공개 서비스에 쓰기 전에 확인한다.
"""

import base64
import io
import json
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from random import Random
from threading import Lock
from typing import Any, NamedTuple
from uuid import UUID

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.catalog.photos import file_of
from app.contract import Attributes, Category, Fit, Length, ProductKind
from app.db import get_engine
from app.trend import datalab
from app.trend.looks import (
    Comparison,
    Example,
    Found,
    Post,
    change,
    grew,
    save,
    shares,
    strong,
    votes,
)

SNAPS = Path(__file__).parent / "trend_crawl" / "out" / "yearly"
READ = SNAPS / "read.jsonl"
KINDS_READ = SNAPS / "kinds.jsonl"  # 두 번째 읽기에서 고른 옷의 종류
CHECKED = SNAPS / "products.jsonl"  # 상품 사진에서 읽은 옷의 종류
SOURCES = {"YouTubeScenes": 3, "Instagram": 1, "TikTok": 1}  # 사진 한 장의 장면 수
YEAR = 2026
MODEL = "global.amazon.nova-2-lite-v1:0"
GAP = 1.0  # 초. 한도에 걸리면 기다렸다가 다시 보낸다
TURN = Lock()
CLOSE = 50  # 사진마다 부위별로 남길 상품 수
# 부위의 모양이 닮은 정도(1)에 견준 옷 이름과 색의 몫
NAME_WEIGHT, COLOR_WEIGHT = 1.5, 0.7
# 벡터가 이만큼 가까우면 같은 사진이다. 0.92에서 다른 사진이 처음 섞였다. 다시 압축한
# 사진은 모두, 가장자리를 자르면 82%, 큰 글자를 얹으면 60%를 찾는다
SAME = 0.93
CHECK = 60  # 유행하는 옷인지 확인할 상품 수. 이름이 가까운 것부터다
USUAL = 120  # 사진 속 부위의 평균을 낼 장면 수
SIZE = 128  # 부위를 나눈 결과의 크기
# 부위 → (segformer의 번호, 이보다 작게 보이면 쓰지 않는 넓이)
REGIONS = {
    "upper": ((4, 7), 0.01),
    "lower": ((5, 6), 0.005),
    "shoes": ((9, 10), 0.002),
}
REGION_OF = {
    "outer": "upper",
    "top": "upper",
    "dress": "upper",
    "bottom": "lower",
    "shoes": "shoes",
}

# 세는 옷과 화면에 보일 이름. 와이드 팬츠처럼 늘 입는 것도 함께 세야 비중을 견줄 수 있다
WEARS = {
    "mini_skirt": "미니스커트",
    "midi_long_skirt": "롱스커트",
    "wide_pants": "와이드 팬츠",
    "slim_pants": "슬림 팬츠",
    "wide_jeans": "와이드 데님",
    "skinny_jeans": "스키니진",
    "shorts": "쇼트 팬츠",
    "padding": "패딩",  # 숏패딩과 롱패딩은 읽는 모델이 길이를 가리지 못해 합친다
    "fur": "퍼 아우터",
    "shearling": "무스탕",
    "long_coat": "롱코트",
    "leather_jacket": "가죽 재킷",
    "blazer": "블레이저",
    "cardigan": "카디건",
    "turtleneck": "터틀넥",
    "long_boots": "롱부츠",
    "ankle_boots": "앵클부츠",
    "heels": "힐",
    "flats": "플랫슈즈",
    "loafers": "로퍼",
    "sneakers": "스니커즈",
}
# 검색에서 함께 세는 말. 2026-12-30에 결과를 보기 전에 정했다
SEARCHED = {
    "미니스커트": ("미니스커트", "미니치마"),
    "롱스커트": ("롱스커트", "롱치마"),
    "와이드 팬츠": ("와이드팬츠", "와이드바지"),
    "슬림 팬츠": ("슬림팬츠", "슬림바지", "일자바지"),
    "와이드 데님": ("와이드데님", "와이드청바지", "와이드데님팬츠"),
    "스키니진": ("스키니진", "스키니청바지"),
    "쇼트 팬츠": ("숏팬츠", "쇼트팬츠", "반바지"),
    "패딩": ("패딩", "숏패딩", "롱패딩"),
    "퍼 아우터": ("퍼자켓", "퍼재킷", "퍼코트"),
    "무스탕": ("무스탕", "무스탕자켓", "무스탕코트"),
    "롱코트": ("롱코트",),
    "가죽 재킷": ("가죽자켓", "가죽재킷", "레더자켓"),
    "블레이저": ("블레이저", "블레이저자켓"),
    "카디건": ("가디건", "카디건"),
    "터틀넥": ("터틀넥", "목폴라", "폴라티"),
    "롱부츠": ("롱부츠",),
    "앵클부츠": ("앵클부츠",),
    "힐": ("하이힐", "힐구두"),
    "플랫슈즈": ("플랫슈즈",),
    "로퍼": ("로퍼",),
    "스니커즈": ("스니커즈", "운동화"),
}
# 옷의 부위. 상품이 그 옷인지 확인할 때 같은 부위의 다른 옷과 견준다
KINDS = {
    Category.BOTTOM: tuple(WEARS)[:7],
    Category.OUTER: tuple(WEARS)[7:14],
    Category.TOP: ("turtleneck",),
    Category.SHOES: tuple(WEARS)[15:],
}
PART_OF = {kind: part for part, kinds in KINDS.items() for kind in kinds}
# 첫 번째 읽기의 설명에 이 말이 있으면 그 종류일 수 있다
SAID = {
    "turtleneck": "turtleneck|high.?neck|mock neck|roll.?neck",
    "cardigan": "cardigan",
    "blazer": "blazer|suit jacket",
    "leather_jacket": "leather (jacket|coat|blazer)",
    "shearling": "shearling|sherpa|suede|fleece",
    "fur": r"\bfur|fuzzy|fluffy|shaggy",
    "padding": "puffer|padded|quilted|down jacket|down coat|padding",
}
SAID_SHOES = {
    "heels": "heel|pump|stiletto",
    "flats": "flat|ballet|mary jane",
    "loafers": "loafer",
    "sneakers": "sneaker|trainer",
}
PARTS = ("outer", "top", "bottom", "dress", "shoes")
# 이미 읽은 글과 기준이 달라지지 않게 고치지 않는다. 여기의 kinds는 빠뜨리는 것이 많아 쓰지 않는다
FIRST_KINDS = (
    "mini_skirt, midi_long_skirt, wide_pants, slim_pants, wide_jeans, skinny_jeans, "
    "shorts, short_padding, long_padding, fur, shearling, long_coat, leather_jacket, "
    "blazer, cardigan, turtleneck, long_boots, ankle_boots, heels, flats, loafers, "
    "sneakers"
)
PROMPT = f"""This image shows 1 to 3 panels from one fashion post, left to right.
For each panel return one object:
"real": true only if one real person is wearing a clearly visible outfit; false for
  illustrations, CGI or AI-looking renders, collages, products only, runway, or talking heads.
If real is true, also give each garment as a short English phrase with color, material and
length such as "black leather mini skirt", or null when absent or not visible:
"outer", "top", "bottom", "dress", "shoes". A skirt is "bottom", never "dress".
"kinds": every matching value from {FIRST_KINDS}. Use only what is clearly visible.
JSON only: {{"panels": [...]}}"""
# 두 번째 읽기. 장면을 하나씩 보여 주고 부위마다 하나를 고르게 한다. 보기를 촘촘히 두어야
# 맞는 것이 없을 때 엉뚱한 것을 고르지 않는다. 패딩을 앞에 두면 어두운 겉옷을 누빔이라 한다
KIND_PROMPT = """Look at the main person in this photo. For each garment that is worn and visible,
first describe what you see, then choose the closest kind. Use null for a garment that
is absent, hidden, or only held in the hand. Ignore words written on the image. Tights
and stockings are not bottoms.
JSON only: {"outer": {"look": "...", "kind": "..."} or null, "top": ..., "bottom":
..., "shoes": ...}
"look" is a short English phrase with color, material, shape and length.
"kind" for outer: long_coat (smooth wool or trench coat reaching the knee), short_coat
(smooth wool, above the knee), blazer (suit jacket with lapels), leather_jacket,
cardigan (knit, opens in front), hoodie, fleece (short curly pile), shearling (suede
or leather outside, fleece inside), fur (long shaggy hair), short_padding (puffy down
jacket ending at the waist or hip), long_padding (puffy down coat reaching the knee),
other_jacket. Choose padding only when you can clearly see puffy stitched sections; a
dark or thick coat is not padding.
for top: sweater, turtleneck (collar folds up around the neck; a scarf is not a
collar), cardigan (knit, opens in front), hoodie, tshirt_or_shirt, other
for bottom: mini_skirt (ends above the knee), midi_long_skirt (ends at or below the
knee), shorts, wide_pants (loose legs, including loose sweatpants), straight_pants,
flared_pants, slim_pants (tight to the ankle), wide_jeans (loose denim),
straight_jeans, flared_jeans, skinny_jeans (tight denim to the ankle)
for shoes: sneakers, loafers, flats (ballet flats), heels, ankle_boots (shaft ends
just above the ankle, including short fur-lined boots), long_boots (shaft reaches mid-calf
or higher), sandals_or_slippers, other"""
CHECK_PROMPT = """What is the main product in this photo when worn by an adult?
The shop calls it "{name}". Use the name when the photo alone is not clear.
Choose one: {kinds}, other.
mini_skirt ends clearly above the knee (mid-thigh). midi_long_skirt ends below the knee.
A skirt ending around the knee is other. long_boots reach mid-calf or higher.
heels are pumps with a clear heel. flats are ballet flats. Sandals are other.
JSON only: {{"kind": "..."}}"""


def ask(image: Image.Image, prompt: str) -> dict[str, Any] | None:
    """한 장을 읽는다. 답이 JSON이 아니면 None이다."""
    small = image.convert("RGB")
    small.thumbnail((1400, 900))
    with TURN:  # 여럿이 기다려도 보내는 간격은 지킨다
        time.sleep(GAP)
    data = io.BytesIO()
    small.save(data, "JPEG", quality=88)
    source = {"bytes": base64.b64encode(data.getvalue()).decode()}
    body = {
        "modelId": MODEL,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"image": {"format": "jpeg", "source": source}},
                    {"text": prompt},
                ],
            }
        ],
        "inferenceConfig": {"maxTokens": 700, "temperature": 0},
    }
    with tempfile.NamedTemporaryFile("w", suffix=".json") as file:
        json.dump(body, file)
        file.flush()
        command = ["aws", "bedrock-runtime", "converse", "--no-cli-pager"]
        command += ["--cli-input-json", f"file://{file.name}", "--output", "text"]
        command += ["--query", "output.message.content[0].text"]
        for _ in range(20):
            done = subprocess.run(command, capture_output=True, text=True, check=False)
            if "Throttling" not in done.stderr:
                break
            time.sleep(5)
    if done.returncode:
        raise RuntimeError(done.stderr.strip()[-300:])
    text = done.stdout
    try:
        found = json.loads(text[text.index("{") : text.rindex("}") + 1])
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


def saved(path: Path) -> list[dict[str, Any]]:
    # 글에 특수 줄바꿈 문자가 있을 수 있어 splitlines를 쓰지 않는다
    text = path.read_text().rstrip("\n") if path.exists() else ""
    return [json.loads(line) for line in text.split("\n") if line]


def rows() -> list[dict[str, Any]]:
    return [
        {**row, "source": source}
        for source in SOURCES
        for row in saved(SNAPS / f"{source}.jsonl")
    ]


def read_all(posts: Sequence[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """게시물 주소 → 사람이 옷을 입은 장면들. 장면의 번호를 함께 둔다."""
    done = {row["url"]: row["panels"] for row in saved(READ)}

    def read(post: dict[str, Any]) -> tuple[str, list[Any]]:
        with Image.open(SNAPS / post["file"]) as image:
            panels = (ask(image, PROMPT) or {}).get("panels")
        return post["url"], panels if isinstance(panels, list) else []

    left = [post for post in posts if post["url"] not in done]
    with READ.open("a") as out, ThreadPoolExecutor(3) as pool:
        for url, panels in pool.map(read, left):
            done[url] = panels
            row = {"url": url, "panels": panels}
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
    return {
        url: [
            {**panel, "place": place}
            for place, panel in enumerate(panels)
            if isinstance(panel, dict) and panel.get("real") is True
        ]
        for url, panels in done.items()
    }


def possible(panel: dict[str, Any]) -> set[str]:
    """첫 번째 읽기의 설명으로 보아 그럴 수 있는 종류. 폭이나 길이를 안 적었으면 막지 않는다."""
    text = {
        part: str(panel.get(part) or "").lower().replace("_", " ") for part in PARTS
    }
    upper = f"{text['outer']} | {text['top']}"
    lower = text["bottom"]
    outer, shoes = text["outer"], text["shoes"]

    def has(words: str, where: str) -> bool:
        return re.search(words, where) is not None

    found = {kind for kind, words in SAID.items() if has(words, upper)}
    if has("skirt", lower):
        if not has("long|midi|maxi|ankle|knee", lower):
            found.add("mini_skirt")
        if not has("mini|short", lower):
            found.add("midi_long_skirt")
    if has(r"\bshorts\b", lower):
        found.add("shorts")
    slim = has("slim|skinny|fitted|tight|legging", lower)
    wide = has("wide|loose|baggy|sweatpants|jogger", lower)
    if has("jean|denim", lower):
        found |= set() if slim else {"wide_jeans"}
        found |= set() if wide else {"skinny_jeans"}
    elif has("pants|trousers|slacks|chinos|leggings|corduroys", lower):
        # 청바지를 색만 보고 바지라고 적는 일이 많다
        found |= set() if slim else {"wide_pants", "wide_jeans"}
        found |= set() if wide else {"slim_pants"}
    coat = re.sub(r"fur (collar|trim|hood)", "", outer)
    if has("coat", coat) and not has("short|fur|puffer|quilted|padded", coat):
        found.add("long_coat")
    if "boot" in shoes:
        found |= set() if has("ankle|short", shoes) else {"long_boots"}
        found |= set() if has("knee|long|tall|high", shoes) else {"ankle_boots"}
    else:
        found |= {kind for kind, words in SAID_SHOES.items() if has(words, shoes)}
    return found


def confirm(posts: Sequence[dict[str, Any]], panels: dict[str, list[Any]]) -> None:
    """장면마다 옷의 종류를 다시 읽어, 두 번의 읽기가 모두 맞다고 한 것만 남긴다.

    한 번만 읽으면 많이 틀린다. 정답을 붙인 72장에서 고른 종류가 맞는 비율이 67%에서
    86%로, 분명히 보이는 옷을 찾는 비율이 62%에서 73%로 올랐다.
    정답은 Claude가 붙였고, 규칙도 이 72장을 보며 다듬어 처음 보는 사진에서는 더 낮을 수 있다.
    """
    done = {(row["url"], row["place"]): row for row in saved(KINDS_READ)}

    def read(job: tuple[dict[str, Any], int]) -> dict[str, Any]:
        post, place = job
        found = ask(scene(post, place), KIND_PROMPT)
        if not found or not any(part in found for part in PARTS):
            raise ValueError("두 번째 사진 판독에 부위별 응답이 없습니다")
        parts = {
            part: {"kind": value.get("kind"), "look": value.get("look")}
            for part, value in found.items()
            if part in PARTS and isinstance(value, dict)
        }
        return {
            "url": post["url"],
            "place": place,
            "parts": parts,
            "kinds": [str(value["kind"]) for value in parts.values() if value["kind"]],
        }

    left = [
        (post, panel["place"])
        for post in posts
        for panel in panels[post["url"]]
        if (post["url"], panel["place"]) not in done
    ]
    with KINDS_READ.open("a") as out, ThreadPoolExecutor(5) as pool:
        for row in pool.map(read, left):
            done[row["url"], row["place"]] = row
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
    for post in posts:
        for panel in panels[post["url"]]:
            confirm_panel(panel, done[post["url"], panel["place"]])


def generic_trousers(words: str, kinds: set[str]) -> str | None:
    """두 판독이 바지에는 동의하고 핏만 다르면 바지 이름까지만 쓴다."""
    if not re.search(
        r"\b(pants|trousers|jeans?|denim|slacks)\b",
        words.replace("_", " "),
        re.IGNORECASE,
    ):
        return None
    if not any(k.endswith(("_pants", "_jeans")) for k in kinds):
        return None
    if re.search(r"jean|denim", words, re.IGNORECASE) and any(
        k.endswith("_jeans") for k in kinds
    ):
        return "jeans"
    return "pants"


def confirm_panel(panel: dict[str, Any], reading: dict[str, Any]) -> None:
    """집계용 종류와 추천에 쓸 부위별 설명을 나눈다. 옛 캐시는 종류만 있다."""
    second = {
        "padding" if kind in ("short_padding", "long_padding") else kind
        for kind in reading["kinds"]
    }
    agreed = second & possible(panel) & set(WEARS)
    panel["kinds"] = sorted(agreed)
    panel.pop("shoe_kind", None)
    first = {
        p: panel[p]
        for p in PARTS
        if isinstance(panel.get(p), str)
        and panel[p].lower() not in ("none", "null", "not visible", "")
    }
    parts = reading.get("parts")
    verified: dict[str, str] = {}
    for part, words in first.items():
        if (
            part == "bottom"
            and re.search(
                r"\b(tights|stockings|pantyhose|dress)\b", words, re.IGNORECASE
            )
            and not re.search(r"\b(skirt|shorts|pants|jeans)\b", words, re.IGNORECASE)
        ):
            continue
        if part == "dress":
            # 두 번째 판독에서는 원피스를 따로 묻지 않는다.
            verified[part] = words
            continue
        if parts is not None and part not in parts:
            continue
        detail = parts.get(part, {}) if parts is not None else {}
        kind = detail.get("kind")
        if kind in ("short_padding", "long_padding"):
            kind = "padding"
        allowed = possible({part: words})
        if part == "shoes":
            # 한쪽에서만 부츠 길이를 말하면 특정 기장을 강제하지 않는다.
            shoe_words = detail.get("look")
            shoe_options = possible({"shoes": shoe_words}) if shoe_words else allowed
            if (
                len(allowed) != 1
                or not (allowed & agreed & shoe_options)
                or (kind and kind not in agreed)
            ):
                verified[part] = "shoes"
                continue
            panel["shoe_kind"] = next(iter(allowed))
        elif part == "bottom" and not (allowed & agreed):
            # 일자 바지처럼 집계 대상 밖인 표현도 바지라면 추천에는 쓸 수 있다.
            generic = generic_trousers(words, second if parts is None else {str(kind)})
            if generic:
                verified[part] = generic
            continue
        elif kind in WEARS and kind not in allowed:
            continue
        elif parts is None and allowed and not (allowed & agreed):
            # 종류가 엇갈려도 두 번 모두 겉옷을 봤다면 겉옷 전체로만 비교한다.
            if part == "outer" and second & {
                *KINDS[Category.OUTER],
                "short_coat",
                "fleece",
                "other_jacket",
            }:
                verified[part] = "jacket"
            elif part == "top" and second & {"sweater", "tshirt_or_shirt", "hoodie"}:
                verified[part] = "top"
            continue
        look = detail.get("look")
        verified[part] = look if isinstance(look, str) and look.strip() else words
    panel["verified"] = verified


def as_post(row: dict[str, Any], panels: Sequence[dict[str, Any]]) -> Post:
    seen = Counter(
        kind for panel in panels for kind in set(panel.get("kinds") or []) & set(WEARS)
    )
    wears = {WEARS[kind]: count / len(panels) for kind, count in seen.items()}
    query = re.sub(r"^20\d\d ", "", row["tag"])
    return Post(row["source"], query, row["year"], row["views"], row["likes"], wears)


def searched(start: date, end: date) -> dict[str, float]:
    """옷마다 start~end의 검색량이 작년의 몇 배인지. 받지 못한 옷은 뺀다."""
    found = {}
    for name, words in SEARCHED.items():
        try:
            series = datalab.weekly(words, end, start - timedelta(weeks=54))
        except datalab.NoKey as error:
            print("검색을 보지 않음:", error)
            return {}
        except datalab.Unavailable as error:
            print("검색량을 받지 못함", name, error)
            continue
        if (value := change(series.weeks, series.values, start)) is not None:
            found[name] = value
    return found


def scene(row: dict[str, Any], place: int) -> Image.Image:
    with Image.open(SNAPS / row["file"]) as image:
        width = image.width // SOURCES[row["source"]]
        left = min(place, SOURCES[row["source"]] - 1) * width
        return image.convert("RGB").crop((left, 0, left + width, image.height))


class Region(NamedTuple):
    vector: Any
    color: Any  # Lab


# 현재 수집 기간은 겨울 코디다. 상품명에서 확실한 정보만 먼저 쓴다.
SUMMER = re.compile(
    r"샌들|쪼리|슬리퍼|오픈토|여름용|썸머|민소매|나시|\b(sandals?|flip flops?|"
    r"open.toe|peep.toe|summer|sleeveless|tank top|short.sleeve)\b",
    re.IGNORECASE,
)
NOT_BOTTOM = re.compile(
    r"스타킹|타이즈|팬티|\b(tights|stockings|pantyhose|lingerie)\b", re.IGNORECASE
)
SHOE_NAMES = {
    "long_boots": r"롱부츠|니하이|싸이하이|knee.high|tall boots|long boots",
    "ankle_boots": r"앵클부츠|첼시부츠|숏부츠|ankle boots|bootie|chelsea",
    "loafers": r"로퍼|모카신|loafer|moccasin",
    "sneakers": r"스니커즈|운동화|sneaker|trainer",
    "flats": r"플랫슈즈|발레리나|ballet flat",
    "heels": r"하이힐|펌프스|stiletto|pump",
}


def shoe_kind(name: str) -> str | None:
    name = (
        re.sub(r"\s+", "", name.lower()) if re.search("[가-힣]", name) else name.lower()
    )
    return next(
        (k for k, pattern in SHOE_NAMES.items() if re.search(pattern, name)), None
    )


def proportions(words: str) -> tuple[Length | None, Fit | None]:
    """사진 설명에 직접 나온 기장과 핏만 쓴다."""
    text = words.lower().replace("_", " ")
    length = None
    if re.search(r"\b(cropped|mini|short|shorts)\b|미니|숏|크롭", text):
        length = Length.SHORT
    elif re.search(r"\b(long|midi|maxi|full.length)\b|롱|미디|맥시", text):
        length = Length.LONG
    fit = None
    if re.search(r"\b(slim|skinny|tight|fitted)\b|슬림|스키니", text):
        fit = Fit.SLIM
    elif re.search(
        r"\b(wide|loose|baggy|oversized|relaxed)\b|와이드|루즈|오버핏", text
    ):
        fit = Fit.OVERSIZED
    elif re.search(r"\b(straight|regular)\b|일자|스트레이트|레귤러", text):
        fit = Fit.REGULAR
    return length, fit


class Matcher:
    """사진 속 부위와 우리 상품의 모양, 색, 이름을 견준다."""

    def __init__(self) -> None:
        import numpy
        import open_clip
        import torch
        import transformers

        self.np, self.torch = numpy, torch
        name = "hf-hub:Marqo/marqo-fashionSigLIP"
        self.model, _, self.prepare = open_clip.create_model_and_transforms(name)
        self.model.eval()
        self.words = open_clip.get_tokenizer(name)
        name = "mattmdjaga/segformer_b2_clothes"
        self.cut = transformers.SegformerImageProcessor.from_pretrained(name)
        load = transformers.AutoModelForSemanticSegmentation.from_pretrained
        self.parts = load(name, use_safetensors=True).eval()
        self.ids: dict[str, list[UUID]] = {}
        self.vectors: dict[str, Any] = {}
        self.colors: dict[str, Any] = {}
        self.usual: dict[str, Any] = {}
        self.catalog: dict[UUID, tuple[Attributes, str]] = {}
        self.shoe_types: dict[UUID, str] = {}

    def learn_products(self, products: Iterable[tuple[UUID, Category, str]]) -> None:
        images: dict[str, list[Image.Image]] = {}
        for product, category, url in products:
            try:
                with Image.open(file_of(url)) as image:
                    images.setdefault(category.value, []).append(image.convert("RGB"))
            except (OSError, ValueError) as error:
                print("상품 사진을 열지 못함", product, type(error).__name__)
                continue
            self.ids.setdefault(category.value, []).append(product)
        for part, found in images.items():
            self.vectors[part] = self.embed(found)
            colors = [self.center_color(image) for image in found]
            self.colors[part] = self.torch.stack(colors)

    def classify_shoes(self) -> None:
        """상품명으로 구분하기 어려운 신발은 사진과 종류별 설명을 비교한다."""
        if "shoes" not in self.ids:
            return
        prompts = {kind: kind.replace("_", " ") for kind in SHOE_NAMES}
        prompts["open"] = "open toe sandals or flip flops"
        with self.torch.inference_mode():
            text = self.words([f"a photo of {name}" for name in prompts.values()])
            vectors = self.model.encode_text(text, normalize=True)
            scores = self.vectors["shoes"] @ vectors.T
        classes = list(prompts)
        for product, index in zip(
            self.ids["shoes"], scores.argmax(1).tolist(), strict=True
        ):
            _, name = self.catalog[product]
            self.shoe_types[product] = shoe_kind(name) or classes[index]

    def eligible(self, product: UUID, shoe: str | None) -> bool:
        attrs, name = self.catalog[product]
        if SUMMER.search(name) or (
            attrs.category == Category.BOTTOM and NOT_BOTTOM.search(name)
        ):
            return False
        if attrs.category != Category.SHOES:
            return True
        kind = self.shoe_types[product]
        return kind != "open" and (shoe is None or shoe == kind)

    def named(self, part: str, words: str) -> Any:
        """그 부위의 상품마다 사진이 이름과 가까운 정도."""
        with self.torch.inference_mode():
            text = self.words([f"a photo of {words}"])
            return self.vectors[part] @ self.model.encode_text(text, normalize=True)[0]

    def lab(self, image: Image.Image) -> Any:
        np = self.np
        value = np.asarray(image).astype(float) / 255
        value = np.where(
            value <= 0.04045, value / 12.92, ((value + 0.055) / 1.055) ** 2.4
        )
        to_xyz = np.array(
            [
                [0.4124, 0.2126, 0.0193],
                [0.3576, 0.7152, 0.1192],
                [0.1805, 0.0722, 0.9505],
            ]
        )
        xyz = value @ to_xyz / np.array([0.95047, 1, 1.08883])
        f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
        x, y, z = f[..., 0], f[..., 1], f[..., 2]
        return np.stack([116 * y - 16, 500 * (x - y), 200 * (y - z)], -1)

    def center_color(self, image: Image.Image) -> Any:
        """상품 사진 가운데의 색. 옷은 가운데 있고 배경은 가장자리에 있다."""
        middle = self.lab(image.resize((50, 50)))[15:35, 15:35].reshape(-1, 3)
        return self.torch.tensor(self.np.median(middle, 0)).float()

    @staticmethod
    def square(image: Image.Image) -> Image.Image:
        small = image.convert("RGB")
        small.thumbnail((448, 448))
        size = max(small.size)
        board = Image.new("RGB", (size, size), "white")
        left, top = (size - small.width) // 2, (size - small.height) // 2
        board.paste(small, (left, top))
        return board

    def embed(self, images: Sequence[Image.Image]) -> Any:
        batches = []
        with self.torch.inference_mode():
            for start in range(0, len(images), 32):
                batch = images[start : start + 32]
                stack = self.torch.stack([self.prepare(self.square(i)) for i in batch])
                batches.append(self.model.encode_image(stack, normalize=True))
        return self.torch.cat(batches)

    def regions(self, photos: Sequence[Image.Image]) -> list[dict[str, Region]]:
        """사진마다 보이는 부위의 모양 벡터와 색."""
        np = self.np
        crops: list[Image.Image] = []
        places: list[tuple[int, str, Any]] = []
        for number, photo in enumerate(photos):
            with self.torch.inference_mode():
                pixels = self.cut(images=[photo], return_tensors="pt")
                labels = self.parts(**pixels).logits.argmax(1).numpy()[0]
            colors = self.lab(photo.resize((SIZE, SIZE)))
            for region, (classes, least) in REGIONS.items():
                y, x = np.where(np.isin(labels, classes))
                if len(x) < least * SIZE * SIZE:
                    continue
                left, right = np.percentile(x, [1, 99])
                top, bottom = np.percentile(y, [1, 99])
                box = (
                    int(left * photo.width / SIZE),
                    int(top * photo.height / SIZE),
                    int((right + 1) * photo.width / SIZE),
                    int((bottom + 1) * photo.height / SIZE),
                )
                crops.append(photo.crop(box))
                color = self.torch.tensor(np.median(colors[y, x], 0)).float()
                places.append((number, region, color))
        found: list[dict[str, Region]] = [{} for _ in photos]
        if crops:
            vectors = self.embed(crops)
            for (number, region, color), vector in zip(places, vectors, strict=True):
                found[number][region] = Region(vector, color)
        return found

    def learn_usual(self, photos: Sequence[Image.Image]) -> None:
        """부위마다 사진들의 평균. 사람과 배경처럼 늘 나오는 것을 빼는 데 쓴다."""
        seen = self.regions(photos)
        for region in REGIONS:
            vectors = [found[region].vector for found in seen if region in found]
            if vectors:
                self.usual[region] = self.torch.stack(vectors).mean(0)

    def close(
        self,
        photo: dict[str, Region],
        garments: dict[str, str],
        trend: tuple[str, Collection[UUID]] | None = None,
        *,
        shoe: str | None = None,
        comparisons: dict[UUID, Comparison] | None = None,
    ) -> dict[UUID, float]:
        """부위마다 가장 닮은 상품 CLOSE개와 닮은 정도(0~1).

        trend는 유행하는 옷의 부위와 그 옷인 상품이다. 그 부위에서는 그 상품만 고른다.
        """

        def spread(values: Any) -> Any:
            return (values - values.mean()) / (values.std(correction=0) + 1e-6)

        def unit(values: Any) -> Any:
            return values / (values.norm(dim=-1, keepdim=True) + 1e-9)

        found: dict[UUID, float] = {}
        for part, words in garments.items():
            if part not in self.vectors:
                return {}
            vectors = self.vectors[part]
            total = NAME_WEIGHT * spread(self.named(part, words))
            region = REGION_OF[part]
            shape = None
            # 상체 한 영역을 겉옷과 이너에 중복 적용하지 않는다.
            if (
                region in photo
                and region in self.usual
                and not (part == "top" and "outer" in garments)
            ):
                seen = photo[region]
                shape = unit(vectors - vectors.mean(0)) @ unit(
                    seen.vector - self.usual[region]
                )
                away = (self.colors[part] - seen.color).norm(dim=1)
                total = total + spread(shape) + COLOR_WEIGHT * spread(-away)
            order = total.argsort(descending=True).tolist()
            if trend and part == trend[0]:
                order = [i for i in order if self.ids[part][i] in trend[1]]
                if not order:
                    return {}
            if comparisons is not None:
                order = [i for i in order if self.eligible(self.ids[part][i], shoe)]
                if not order:
                    # 확인한 부위의 조건을 지킬 수 없으면 다른 사진을 쓴다.
                    return {}
            length, fit = proportions(words)
            order = order[: CLOSE + 1]
            top, last = float(total[order[0]]), float(total[order[-1]])
            gap = top - last
            for i in order[:CLOSE]:
                near = (float(total[i]) - last) / gap if gap else 1.0
                product = self.ids[part][i]
                found[product] = near
                if comparisons is not None:
                    attrs, name = self.catalog[product]
                    name_length, name_fit = proportions(name)
                    product_length = attrs.length or name_length
                    product_fit = attrs.fit or name_fit
                    delta = None
                    if shape is not None:
                        diff = self.colors[part][i] - photo[region].color
                        delta = (float(diff[0]), float(diff[1]), float(diff[2]))
                    comparisons[product] = Comparison(
                        part=part,
                        visual=float(shape[i]) if shape is not None else None,
                        delta=delta,
                        length_differs=bool(
                            length and product_length and length != product_length
                        ),
                        fit_differs=bool(fit and product_fit and fit != product_fit),
                    )
        return found


def first_seen(
    scenes: Sequence[tuple[str, str]], vectors: Any, same: float = SAME
) -> list[bool]:
    """장면마다 처음 올라온 것인지. scenes는 (게시물 주소, 올린 때)다.

    먼저 올라온 다른 게시물의 장면과 같으면 다시 올린 것이다. 작년 사진을 올해 다시 올린
    것도 작년 것으로만 센다. 한 게시물 안의 비슷한 장면은 이미 한 표라 견주지 않는다.
    """
    near = vectors @ vectors.T >= same
    return [
        not any(
            scenes[other][0] != url and (scenes[other][1], other) < (posted, number)
            for other in near[number].nonzero()[:, 0].tolist()
        )
        for number, (url, posted) in enumerate(scenes)
    ]


def products_of(
    kind: str, matcher: Matcher, shown: dict[UUID, tuple[str, str]]
) -> set[UUID]:
    """그 옷인 상품. 가까운 CHECK개의 사진과 이름을 보고 확인한다. 답은 남겨 둔다.

    shown은 상품의 이름과 사진 주소다.
    """
    part = PART_OF[kind]
    if part.value not in matcher.ids:
        return set()
    order = matcher.named(part.value, kind.replace("_", " ")).argsort(descending=True)
    ids = [matcher.ids[part.value][i] for i in order[:CHECK].tolist()]
    done = {row["product"]: row["kind"] for row in saved(CHECKED)}

    def check(product: UUID) -> tuple[str, Any]:
        name, url = shown[product]
        prompt = CHECK_PROMPT.format(name=name, kinds=", ".join(KINDS[part]))
        with Image.open(file_of(url)) as image:
            return str(product), (ask(image, prompt) or {}).get("kind")

    left = [product for product in ids if str(product) not in done]
    with CHECKED.open("a") as out, ThreadPoolExecutor(3) as pool:
        for product, found in pool.map(check, left):
            done[product] = found
            out.write(json.dumps({"product": product, "kind": found}) + "\n")
            out.flush()
    return {product for product in ids if done[str(product)] == kind}


def garments_of(panel: dict[str, Any]) -> dict[str, str]:
    """첫 번째 설명을 그대로 검색에 쓰면 제외한 옷이 다시 들어온다."""
    return dict(panel["verified"])


def main(dry: bool) -> None:
    kept = [row for row in rows() if row["year"] in (YEAR - 1, YEAR)]
    panels = read_all(kept)
    confirm(kept, panels)
    matcher = Matcher()
    found_scenes = [(row, panel) for row in kept for panel in panels[row["url"]]]
    new = first_seen(
        [(row["url"], row["posted_at"]) for row, _ in found_scenes],
        matcher.embed([scene(row, panel["place"]) for row, panel in found_scenes]),
    )
    panels = {row["url"]: [] for row in kept}
    for (row, panel), first in zip(found_scenes, new, strict=True):
        if first:
            panels[row["url"]].append(panel)
    worn = [row for row in kept if panels[row["url"]]]
    posts = [as_post(row, panels[row["url"]]) for row in worn]
    print("게시물", len(kept), "→ 실제 착용", len(worn))
    print("장면", len(new), "중 다시 올린 것", new.count(False))
    print(Counter((post.source, post.year) for post in posts))
    days = [
        datetime.fromisoformat(row["posted_at"]).date()
        for row in kept
        if row["year"] == YEAR
    ]
    changes = searched(min(days), min(max(days), datalab.today() - datalab.DAY))
    hot = strong(changes)
    trends = []
    for name in WEARS.values():
        found = shares(posts, name, YEAR)
        trends.append(Found(name, found, name in hot))
        if any(share.posts for share in found.values()):
            text = ", ".join(
                f"{source} {share.before:.0%}→{share.now:.0%}({share.posts}건)"
                for source, share in found.items()
            )
            mark = "    "
            if grew(found):
                mark = "유행(확신 높음)" if name in hot else "유행(확신 보통)"
            search = f"검색 {changes[name] - 1:+.0%}" if name in changes else ""
            print(mark, name, text, search)
    rising = [trend for trend in trends if grew(trend.shares)]
    if dry or not rising:
        return

    with Session(get_engine()) as session:
        products = session.execute(
            select(
                Product.id, Product.attributes, Product.image_url, Product.name
            ).where(
                Product.kind != ProductKind.SYNTHETIC, Product.image_url.is_not(None)
            )
        ).all()
        matcher.learn_products((i, a.category, url or "") for i, a, url, _ in products)
        matcher.catalog = {i: (a, name or "") for i, a, _, name in products}
        matcher.classify_shoes()
        shown = {i: (name or "", url or "") for i, _, url, name in products}
        kind_of = {name: kind for kind, name in WEARS.items()}
        right = {t.name: products_of(kind_of[t.name], matcher, shown) for t in rising}
        print("그 옷인 상품", {name: len(found) for name, found in right.items()})
        weights = votes(posts)
        places = [
            (trend, row, weight, panel)
            for trend in rising
            for row, weight in zip(worn, weights, strict=True)
            if row["year"] == YEAR
            for panel in panels[row["url"]]
            if trend.name in {WEARS.get(kind) for kind in panel.get("kinds") or []}
        ]
        # 유행하는 옷만 보면 그 옷의 특징이 평균에 섞여 빠지므로 올해 사진에서 고루 고른다
        scenes = [
            (row, panel["place"])
            for row in worn
            if row["year"] == YEAR
            for panel in panels[row["url"]]
        ]
        some = Random(0).sample(scenes, min(USUAL, len(scenes)))
        matcher.learn_usual([scene(row, place) for row, place in some])
        looks = matcher.regions([scene(row, p["place"]) for _, row, _, p in places])
        for (trend, row, weight, panel), look in zip(places, looks, strict=True):
            kind = kind_of[trend.name]
            part = PART_OF[kind]
            garments = garments_of(panel)
            if part.value not in garments:
                continue
            if part == Category.SHOES and panel.get("shoe_kind") != kind:
                continue
            comparisons: dict[UUID, Comparison] = {}
            close = matcher.close(
                look,
                garments,
                (part.value, right[trend.name]),
                shoe=panel.get("shoe_kind"),
                comparisons=comparisons,
            )
            if right[trend.name] & close.keys():
                posted = datetime.fromisoformat(row["posted_at"])
                key = f"{row['url']}#{panel['place']}"
                trend.examples.append(
                    Example(
                        key, row["source"], posted, weight, part, close, comparisons
                    )
                )
        print("저장한 트렌드", save(session, rising), "사진", len(places))


if __name__ == "__main__":
    main("--dry" in sys.argv)
