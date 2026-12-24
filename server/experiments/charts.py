"""실험 그래프를 SVG로 그린다. 같은 숫자면 언제나 같은 파일이 나온다."""

from collections.abc import Mapping, Sequence
from typing import NamedTuple

INK, SOFT, GRID = "#191919", "#666666", "#e6e6e6"
# 인기순은 견줄 기준이라 회색 점선이고, 나머지 셋이 색을 쓴다
STYLES = (
    (SOFT, ' stroke-dasharray="5 4"'),
    ("#f47230", ""),
    ("#00b894", ""),
    ("#257de0", ""),
)
WIDTH = 960


class Point(NamedTuple):
    mean: float
    half: float  # 95% 구간의 반쪽 폭


def label(
    x: float, y: float, text: str, size: int = 12, color: str = SOFT, extra: str = ""
) -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}"{extra}>'
        f"{text}</text>"
    )


MIDDLE, END, BOLD = ' text-anchor="middle"', ' text-anchor="end"', ' font-weight="600"'


def svg(title: str, height: int, body: Sequence[str]) -> str:
    head = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" '
        f'role="img" aria-label="{title}" font-family="Pretendard, Apple SD '
        'Gothic Neo, Malgun Gothic, Noto Sans KR, sans-serif">'
    )
    paper = f'<rect width="{WIDTH}" height="{height}" fill="#ffffff"/>'
    return "\n".join(
        [head, paper, label(24, 32, title, 18, INK, BOLD), *body, "</svg>\n"]
    )


def curves(
    title: str,
    ticks: Sequence[int],
    names: Sequence[str],
    panels: Mapping[str, Sequence[Sequence[Point]]],
) -> str:
    """종류마다 한 칸, 방법마다 선 하나. 띠는 95% 구간이다."""
    body = []
    for i, (name, (color, dash)) in enumerate(zip(names, STYLES, strict=True)):
        x = 24 + i * 170
        body.append(
            f'<line x1="{x}" y1="56" x2="{x + 24}" y2="56" stroke="{color}" '
            f'stroke-width="2.5"{dash}/>'
        )
        body.append(label(x + 32, 60, name, 13, INK))
    body.append(
        label(WIDTH - 24, 60, "띠: 95% 구간 · 아무거나 고르면 약 25%", 12, SOFT, END)
    )

    wide, tall, low, high = 260, 190, 20, 80
    for n, (panel, lines) in enumerate(panels.items()):
        left, top = 56 + n % 3 * 305, 112 + n // 3 * 270

        def px(i: int, left: int = left) -> float:
            return left + ticks[i] / ticks[-1] * wide

        def py(value: float, top: int = top) -> float:
            return top + (high - value) / (high - low) * tall

        body.append(label(left, top - 14, panel, 14, INK, BOLD))
        for value in range(low, high + 1, 20):
            y = py(value)
            body.append(
                f'<line x1="{left}" y1="{y:.1f}" x2="{left + wide}" y2="{y:.1f}" '
                f'stroke="{GRID}"/>'
            )
            body.append(label(left - 8, y + 4, f"{value}%", 11, SOFT, END))
        for i, tick in enumerate(ticks):
            if tick % 10 == 0:
                body.append(label(px(i), top + tall + 18, str(tick), 11, SOFT, MIDDLE))
        body.append(label(left + wide, top + tall + 34, "행동 수", 11, SOFT, END))
        for line, (color, dash) in zip(lines, STYLES, strict=True):
            upper = [
                f"{px(i):.1f},{py(p.mean + p.half):.1f}" for i, p in enumerate(line)
            ]
            lower = [
                f"{px(i):.1f},{py(p.mean - p.half):.1f}" for i, p in enumerate(line)
            ]
            band = " ".join(upper + lower[::-1])
            path = " ".join(f"{px(i):.1f},{py(p.mean):.1f}" for i, p in enumerate(line))
            body.append(f'<polygon points="{band}" fill="{color}" opacity="0.15"/>')
            body.append(
                f'<polyline points="{path}" fill="none" stroke="{color}" '
                f'stroke-width="2" stroke-linejoin="round"{dash}/>'
            )
    return svg(title, 640, body)


def gaps(title: str, rows: Sequence[str], panels: Mapping[str, Sequence[Point]]) -> str:
    """0이면 칸별 모델과 같다. 점은 평균, 선은 95% 구간이다."""
    left, wide, top, step = 180, 230, 104, 36
    reach = max(abs(p.mean) + p.half for line in panels.values() for p in line)
    limit = 5 * (int(reach // 5) + 1)
    bottom = top + step * len(rows)
    body = [
        label(24, 56, "왼쪽: 빼면 나빠진다 · 오른쪽: 빼면 좋아진다 · 선: 95% 구간", 13)
    ]
    for i, row in enumerate(rows):
        body.append(label(left - 16, top + step * i + 22, row, 13, INK, END))
    for n, (panel, points) in enumerate(panels.items()):
        start = left + n * (wide + 24)

        def px(value: float, start: int = start) -> float:
            return start + (value + limit) / (2 * limit) * wide

        body.append(label(px(0), top - 14, panel, 14, INK, BOLD + MIDDLE))
        for value in (-limit / 2, 0, limit / 2):
            x, color = px(value), SOFT if value == 0 else GRID
            body.append(
                f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{bottom}" '
                f'stroke="{color}"/>'
            )
            tick = f"{value:+g}%p" if value else "0"
            body.append(label(x, bottom + 18, tick, 11, SOFT, MIDDLE))
        for i, p in enumerate(points):
            y = top + step * i + 18
            body.append(
                f'<line x1="{px(p.mean - p.half):.1f}" y1="{y}" '
                f'x2="{px(p.mean + p.half):.1f}" y2="{y}" stroke="#257de0" '
                'stroke-width="2"/>'
            )
            body.append(
                f'<circle cx="{px(p.mean):.1f}" cy="{y}" r="4.5" fill="#257de0"/>'
            )
    return svg(title, bottom + 36, body)
