"""가상 상품 그림을 그려 images/에 저장한다: `uv run python -m app.catalog.draw`

외부 사진, 글꼴, 라이브러리를 쓰지 않고 도형을 직접 칠한다.
"""

import struct
import zlib
from pathlib import Path

from app.catalog.virtual import RGB, build
from app.contract import ColorName, Pattern

IMAGES = Path(__file__).parent / "images"
WIDTH, HEIGHT = 480, 600
Points = list[tuple[int, int]]


def box(left: int, top: int, right: int, bottom: int) -> Points:
    return [(left, top), (right, top), (right, bottom), (left, bottom)]


def mirrored(points: Points) -> Points:
    return [(WIDTH - x, y) for x, y in points]


def upper(hem: int, sleeve: int, width: int = 90) -> list[Points]:
    left, right = 240 - width, 240 + width
    body = [(200, 120), (280, 120), (right, 150), (right, hem), (left, hem),
            (left, 150)]  # fmt: skip
    arm = [(left, 150), (left - 55, sleeve), (left - 15, sleeve + 15), (left + 5, 230)]
    return [body, arm, mirrored(arm)]


def legs(hem: int, outer: int, inner: int) -> list[Points]:
    leg = [(165, 150), (240, 150), (240, 240), (240 - inner, hem), (240 - outer, hem)]
    return [box(165, 120, 315, 160), leg, mirrored(leg)]


SHAPES: dict[str, list[Points]] = {
    "jacket": upper(430, 420),
    "coat": upper(540, 420),
    "blouson": upper(370, 410, 100),
    "puffer": upper(420, 420, 112),
    "tee": upper(440, 230),
    "shirt": upper(450, 420, 85),
    "sweater": upper(420, 410),
    "hoodie": [*upper(430, 420, 100), [(185, 130), (240, 60), (295, 130)]],
    "pants": legs(520, 80, 15),
    "wide_pants": legs(520, 120, 10),
    "shorts": legs(330, 85, 12),
    "mini_skirt": [[(180, 180), (300, 180), (340, 340), (140, 340)]],
    "long_skirt": [[(185, 130), (295, 130), (370, 500), (110, 500)]],
    "sneakers": [
        [(80, 360), (130, 280), (210, 280), (260, 340), (390, 370), (400, 420),
         (80, 420)]
    ],
    "loafers": [
        [(80, 350), (170, 330), (230, 370), (380, 370), (400, 420), (80, 420)]
    ],
    "boots": [
        [(130, 190), (230, 190), (240, 330), (390, 370), (400, 440), (130, 440)]
    ],
    "tint": [box(200, 240, 280, 500), box(215, 130, 265, 235)],
    "lipstick": [
        box(190, 330, 290, 500),
        [(205, 325), (205, 200), (275, 150), (275, 325)],
    ],
    "bottle": [box(170, 210, 310, 500), box(210, 140, 270, 210)],
    "dropper": [box(180, 280, 300, 500), box(205, 220, 275, 280),
                box(225, 140, 255, 220)],
    "jar": [box(130, 300, 350, 470), box(145, 250, 335, 295)],
    "pump": [box(170, 250, 310, 510), box(220, 180, 260, 250),
             box(180, 150, 260, 180)],
}  # fmt: skip


def spans(polygon: Points, y: int) -> list[tuple[int, int]]:
    """가로줄 y에서 다각형 안쪽인 구간."""
    edges = zip(polygon, polygon[1:] + polygon[:1], strict=True)
    xs = sorted(
        round(x1 + (y + 0.5 - y1) * (x2 - x1) / (y2 - y1))
        for (x1, y1), (x2, y2) in edges
        if (y1 <= y) != (y2 <= y)
    )
    return list(zip(xs[::2], xs[1::2], strict=True))


def patterned(pattern: str, x: int, y: int) -> bool:
    match pattern:
        case Pattern.STRIPE:
            return x % 28 < 7
        case Pattern.CHECK:
            return x % 40 < 7 or y % 40 < 7
        case Pattern.DOT:
            return (x % 32 - 16) ** 2 + (y % 32 - 16) ** 2 < 30
        case Pattern.FLORAL:
            u, v = (x + y // 48 * 24) % 48 - 24, y % 48 - 24
            return any(
                (u - a) ** 2 + (v - b) ** 2 < 25
                for a, b in ((-6, 0), (6, 0), (0, -6), (0, 6))
            )
        case Pattern.GRAPHIC:
            return abs(x - 240) + abs(y - 260) < 45
    return False


def png(shape: str, color: ColorName, pattern: str) -> bytes:
    """팔레트 PNG. 0 배경, 1 상품, 2 무늬, 3 외곽선"""
    rows = [bytearray(WIDTH) for _ in range(HEIGHT)]
    for polygon in SHAPES[shape]:
        for y in range(HEIGHT):
            for left, right in spans(polygon, y):
                for x in range(left, right):
                    rows[y][x] = 2 if patterned(pattern, x, y) else 1
    for polygon in SHAPES[shape]:
        for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1], strict=True):
            steps = max(abs(x2 - x1), abs(y2 - y1))
            for i in range(steps + 1):
                x = x1 + (x2 - x1) * i // steps
                y = y1 + (y2 - y1) * i // steps
                rows[y][x : x + 2] = b"\x03\x03"

    base = RGB[color]
    light = sum(base) > 330
    accent = tuple(c * 6 // 10 if light else c + (255 - c) // 2 for c in base)
    outline = tuple(c // 2 for c in base)
    palette = bytes((244, 242, 238, *base, *accent, *outline))

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data)
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    header = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 3, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"PLTE", palette)
        + chunk(b"IDAT", zlib.compress(b"".join(b"\x00" + r for r in rows), 9))
        + chunk(b"IEND", b"")
    )


if __name__ == "__main__":
    IMAGES.mkdir(exist_ok=True)
    for old in IMAGES.glob("*.png"):
        old.unlink()
    names = {p.image_url.rsplit("/", 1)[1] for p in build()[1] if p.image_url}
    for name in sorted(names):
        shape, color, pattern = name.removesuffix(".png").split("-")
        (IMAGES / name).write_bytes(png(shape, ColorName(color), pattern))
    print(f"그림 {len(names)}개")
