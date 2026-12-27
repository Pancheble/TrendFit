"""상품에서 속성과 임베딩을 뽑는 곳. 진짜 모델은 `read`와 `embed`만 바꿔 끼운다.

지금은 외부 API를 부르지 않는 예시다. 글에서는 정해 둔 낱말을 찾고, 사진에서는 배경을
뺀 가장 넓은 색만 본다. 임베딩도 자리를 채우는 값이라 뜻 검색에 쓸 수 없다.
"""

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO
from typing import Annotated, cast
from zlib import crc32

from PIL import Image
from pydantic import Field

from app.catalog.models import TagSource
from app.catalog.virtual import COLOR_WORDS, MATERIAL_WORDS, MOOD_WORDS, RGB
from app.contract import (
    Category,
    ColorName,
    ContractModel,
    Embedding,
    Fit,
    Length,
    Material,
    Mood,
    Pattern,
)

# 모델이나 프롬프트를 바꾸면 이 이름도 바꾼다. 그러면 모든 상품을 다시 태깅한다
NAME = "sample-1"


class Guess[T](ContractModel):
    value: T
    confidence: Annotated[float, Field(ge=0, le=1)]


class Reading(ContractModel):
    """한 출처에서 읽은 속성. 보이지 않거나 적혀 있지 않으면 null이다.

    모델의 답도 이 형식으로 받는다. 계약에 없는 값이 하나라도 있으면 실패다.
    """

    category: Guess[Category] | None = None
    # ponytail: 이름만 받고 Lab은 이름의 대표 값을 쓴다. 같은 이름 안의 차이가
    # 필요해지면 사진에서 잰 값을 함께 받는다
    color: Guess[ColorName] | None = None
    fit: Guess[Fit] | None = None
    pattern: Guess[Pattern] | None = None
    length: Guess[Length] | None = None
    materials: Guess[Annotated[tuple[Material, ...], Field(min_length=1)]] | None = None
    moods: Guess[Annotated[tuple[Mood, ...], Field(min_length=1)]] | None = None


@dataclass
class Source:
    text: str  # 상품명과 설명
    image: bytes | None


@dataclass
class Meter:
    """쓴 돈. 부르고 나서 실패해도 남도록 돌려주지 않고 여기에 더한다."""

    cost_usd: Decimal = Decimal(0)


def read(source: Source, meter: Meter) -> dict[TagSource, Reading]:
    """출처마다 따로 읽는다. 둘을 섞어 버리면 서로 다른지 알 수 없다."""
    readings = {TagSource.TEXT: _read_text(source.text)}
    if source.image:
        readings[TagSource.IMAGE] = _read_image(_shrink(source.image))
    return readings


def embed(source: Source, meter: Meter) -> list[Embedding]:
    counts = [0.0] * 64
    for pair in zip(source.text, source.text[1:], strict=False):
        counts[crc32("".join(pair).encode()) % len(counts)] += 1
    found = [Embedding(model="sample-text", vector=tuple(counts))]
    if source.image:
        pixels = _shrink(source.image).resize((4, 5)).tobytes()
        vector = tuple(value / 255 for value in pixels)
        found.append(Embedding(model="sample-image", vector=vector))
    return found


def _read_text(text: str) -> Reading:
    colors = _find(COLOR_WORDS, text)
    materials = _find(MATERIAL_WORDS, text)
    moods = _find(MOOD_WORDS, text)
    return Reading(
        # 색이 여럿 적혀 있으면 어느 것이 대표 색인지 모른다
        color=Guess(value=colors[0], confidence=1 / len(colors)) if colors else None,
        materials=Guess(value=materials, confidence=1) if materials else None,
        moods=Guess(value=moods, confidence=1) if moods else None,
    )


def _find[T](words: Mapping[T, str], text: str) -> tuple[T, ...]:
    """긴 낱말부터 찾고 지운다. '비건 레더'를 '레더'로 또 세지 않는다."""
    found = []
    for value, word in sorted(words.items(), key=lambda pair: -len(pair[1])):
        text, count = re.subn(rf"(?<!\S){re.escape(word)}(?!\S)", " ", text)
        if count:
            found.append(value)
    return tuple(found)


def _shrink(data: bytes) -> Image.Image:
    with Image.open(BytesIO(data)) as image:
        return image.convert("RGB").resize((60, 75), Image.Resampling.NEAREST)


def _read_image(image: Image.Image) -> Reading:
    pixels = cast(
        list[tuple[int, tuple[int, int, int]]],
        image.getcolors(image.width * image.height),
    )
    background = image.getpixel((0, 0))
    names: Counter[ColorName] = Counter()
    for count, color in pixels:
        if color != background:
            names[_nearest(color)] += count
    if not names:
        return Reading()
    name, count = names.most_common(1)[0]
    return Reading(color=Guess(value=name, confidence=count / names.total()))


def _nearest(color: tuple[int, int, int]) -> ColorName:
    return min(
        RGB,
        key=lambda name: sum(
            (a - b) ** 2 for a, b in zip(RGB[name], color, strict=True)
        ),
    )
