"""렌즈가 사진에서 옷을 알아보는 곳. 진짜 모델은 `read` 하나만 바꿔 끼운다.

지금은 외부 API를 부르지 않는 예시라 옷을 알아보지 못한다. 화면을 끝까지 써 보려고
사진의 모양과 색만 보고 답을 정한다.

- 세로 사진: 하의 한 벌. 종류는 사진과 상관없이 늘 하의다.
- 가로 사진: 왼쪽 절반은 상의, 오른쪽 절반은 하의. 여러 벌일 때의 화면을 보려고 둔다.
- 색: 왼쪽 위 모서리의 색을 배경으로 보고, 그것을 뺀 가장 넓은 색
- 배경 말고 다른 색이 없으면 옷이 없다고 답한다.
"""

from collections import Counter
from io import BytesIO
from typing import Literal

from PIL import Image
from pydantic import BaseModel

from app.catalog.virtual import RGB
from app.contract import ColorName
from app.reco.log import Slot

# 렌즈로 넣을 수 있는 옷의 종류. 저마다 같은 이름의 칸에 들어간다
ClothingSlot = Literal[
    Slot.OUTER, Slot.TOP, Slot.BOTTOM, Slot.DRESS, Slot.SHOES, Slot.BAG
]


class Found(BaseModel):
    slot: ClothingSlot
    color: ColorName | None  # 모르면 null


class LensReading(BaseModel):
    found: list[Found]  # 비었으면 옷이 없고, 둘 이상이면 여러 벌이다
    sample: bool  # 진짜로 알아본 것이 아닌 예시


def read(jpeg: bytes) -> LensReading:
    with Image.open(BytesIO(jpeg)) as image:
        width, height = image.size
        parts: list[tuple[ClothingSlot, tuple[int, int, int, int]]] = (
            [
                (Slot.TOP, (0, 0, width // 2, height)),
                (Slot.BOTTOM, (width // 2, 0, width, height)),
            ]
            if width > height
            else [(Slot.BOTTOM, (0, 0, width, height))]
        )
        colors = [(slot, _color(image.crop(box))) for slot, box in parts]
    return LensReading(
        found=[Found(slot=slot, color=color) for slot, color in colors if color],
        sample=True,
    )


def _color(image: Image.Image) -> ColorName | None:
    small = image.convert("RGB").resize((60, 75), Image.Resampling.NEAREST)
    data = small.tobytes()
    names = [_nearest(data[i : i + 3]) for i in range(0, len(data), 3)]
    left = Counter(name for name in names if name != names[0])
    return left.most_common(1)[0][0] if left else None


def _nearest(pixel: bytes) -> ColorName:
    return min(
        RGB,
        key=lambda name: sum(
            (a - b) ** 2 for a, b in zip(RGB[name], pixel, strict=True)
        ),
    )
