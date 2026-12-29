"""공개 게시물의 대표 이미지와, 영상 5곳의 장면을 모은다(2026-12-29 시험).

server/에서 `python -m experiments.trend_crawl.snaps Instagram 9 겨울코디 데일리룩`.
영상은 저장하지 않고 재생 위치만 옮겨 화면을 찍는다. 로그인하지 않고, 인증 화면이
뜨면 멈춘다. TREND_SOCIAL_INTERACTIVE=1이면 창을 띄워 사람이 직접 인증한다.
이미지는 out/snaps/에만 두고(커밋되지 않음) 세고 나면 지운다.
"""

import hashlib
import io
import json
import os
import re
import sys
import time
from pathlib import Path

from PIL import Image
from playwright.sync_api import Error as BrowserError
from playwright.sync_api import Page as BrowserPage
from playwright.sync_api import sync_playwright

from app.trend.social import SELECTORS, links, parse, ready, render, urls

OUT = Path(__file__).parent / "out" / "snaps"
SPOTS = (0.1, 0.3, 0.5, 0.7, 0.9)  # 길이가 달라도 장수가 같다
LONGEST = 180  # 초. 더 길면 여러 벌이 섞여 5장으로 모자란다
HEIGHT = 640
DELAY = 1.5

# 가장 큰 영상을 맨 위 층에 올려 버튼과 안내창이 함께 찍히지 않게 한다. TikTok은
# 화면을 다시 그리며 되돌려 놓아서 찍기 직전마다 다시 올린다
RAISE = """() => {
  const all = [...document.querySelectorAll('video')];
  const v = all.sort((a, b) => b.clientWidth * b.clientHeight
                             - a.clientWidth * a.clientHeight)[0];
  if (!v || !isFinite(v.duration)) return null;
  v.pause(); v.muted = true; v.controls = false;
  v.id = 'snap'; v.popover = 'manual';
  if (!v.matches(':popover-open')) v.showPopover();
  v.style.cssText = 'position:fixed;inset:0;margin:0;border:0;padding:0;'
    + 'width:360px;height:640px;object-fit:contain;background:#000;opacity:1';
  return v.duration;
}"""
SEEK = """at => new Promise((done, fail) => {
  const v = document.getElementById('snap');
  setTimeout(() => fail(new Error('seek timeout')), 6000);
  v.onseeked = () => requestAnimationFrame(() => requestAnimationFrame(done));
  v.currentTime = at;
})"""


def shrink(data: bytes) -> Image.Image:
    image = Image.open(io.BytesIO(data)).convert("RGB")
    image.thumbnail((HEIGHT, HEIGHT))
    return image


def tiktok_cover(scripts: list[str]) -> str:
    """TikTok은 대표 이미지를 meta가 아니라 게시물 자료에 넣는다."""
    for script in scripts:
        if found := re.search(r'"video":\{.*?"cover":("https[^"]+")', script):
            return str(json.loads(found[1]))
    return ""


def capture(page: BrowserPage, url: str, name: str) -> dict[str, object] | None:
    """게시물 하나. 인증 화면이 뜨면 None이다."""
    began = time.monotonic()
    row: dict[str, object] = {"url": url, "file": name, "cover": False, "frames": 0}
    detail = render(page, url, "video, article img")
    if detail is None:
        return None
    row["posted_at"] = next((date for _, date in detail.records()), "")
    if cover := detail.meta.get("og:image") or tiktok_cover(detail.scripts):
        answer = page.request.get(cover)
        if answer.ok:
            shrink(answer.body()).save(OUT / f"{name}-cover.jpg")
            row["cover"] = True
    row["cover_seconds"] = round(time.monotonic() - began, 1)
    try:
        page.wait_for_function(
            "[...document.querySelectorAll('video')].some(v => v.readyState > 0)",
            timeout=5000,
        )
        length = page.evaluate(RAISE)
    except BrowserError:
        length = None
    row["length"] = length
    if length and length <= LONGEST:
        frames = []
        try:
            for spot in SPOTS:
                page.evaluate(SEEK, length * spot)
                page.evaluate(RAISE)
                frames.append(shrink(page.locator("#snap").screenshot()))
        except BrowserError as error:
            row["error"] = str(error).splitlines()[0][:120]
        if frames:
            sheet = Image.new("RGB", (sum(f.width for f in frames), HEIGHT))
            left = 0
            for frame in frames:
                sheet.paste(frame, (left, 0))
                left += frame.width
            sheet.save(OUT / f"{name}-sheet.jpg")
        row["frames"] = len(frames)
    row["seconds"] = round(time.monotonic() - began, 1)
    return row


def main(name: str, limit: int, tags: list[str]) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    interactive = os.getenv("TREND_SOCIAL_INTERACTIVE") == "1"
    with (
        sync_playwright() as playwright,
        (OUT / f"{name}-{tags[0]}.jsonl").open("w") as log,
    ):
        browser = playwright.chromium.launch(headless=not interactive)
        page = browser.new_page(viewport={"width": 1000, "height": 720})
        try:
            for tag_url in urls(name, tags):
                listing = render(page, tag_url, SELECTORS[name])
                if listing is None or not ready(page):
                    print("멈춤: 목록을 열지 못함")
                    return 1
                page.wait_for_timeout(2000)
                listing = parse(page.content().encode())
                for url in dict.fromkeys(links(name, listing)):
                    if len(seen) >= limit:
                        return 0
                    file = name + "-" + hashlib.sha1(url.encode()).hexdigest()[:8]
                    if url in seen or (OUT / f"{file}-cover.jpg").exists():
                        continue
                    time.sleep(DELAY)
                    try:
                        row = capture(page, url, file)
                    except BrowserError as error:
                        print("건너뜀", type(error).__name__)
                        continue
                    if row is None:
                        print("멈춤: 게시물을 열지 못함")
                        return 1
                    seen.add(url)
                    row["tag_url"] = tag_url
                    log.write(json.dumps(row, ensure_ascii=False) + "\n")
                    log.flush()
        finally:
            browser.close()
            print(name, tags, len(seen), "건")
    return 0


def redo(name: str, part: int, parts: int) -> int:
    """이미 고른 게시물을 다시 찍는다."""
    chosen = [
        json.loads(line)
        for path in sorted(OUT.glob(f"{name}-*.jsonl"))
        for line in path.read_text().splitlines()
    ]
    with (
        sync_playwright() as playwright,
        (OUT / f"redo-{name}-{part}.jsonl").open("w") as log,
    ):
        browser = playwright.chromium.launch(
            headless=os.getenv("TREND_SOCIAL_INTERACTIVE") != "1"
        )
        page = browser.new_page(viewport={"width": 1000, "height": 720})
        for old in chosen[part::parts]:
            time.sleep(DELAY)
            row = capture(page, old["url"], old["file"])
            if row is None:
                print("멈춤: 게시물을 열지 못함")
                return 1
            log.write(json.dumps(row, ensure_ascii=False) + "\n")
        browser.close()
    return 0


if __name__ == "__main__":
    if sys.argv[1] == "redo":
        sys.exit(redo(sys.argv[2], int(sys.argv[3]), int(sys.argv[4])))
    sys.exit(main(sys.argv[1], int(sys.argv[2]), sys.argv[3:]))
