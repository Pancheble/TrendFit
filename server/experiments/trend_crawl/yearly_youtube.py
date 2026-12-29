"""YouTube를 키워드로 검색해 나온 순서대로 열고, 업로드 날짜가 맞으면 장면을 모은다.

server/에서 `python -m experiments.trend_crawl.yearly_youtube 100`. 숫자는 한 해에 모을
건수다. 영상은 받지 않고 YouTube가 공개하는 중간 장면 3장을 쓴다. 봇 확인이 뜨면 멈춘다.
"""

import html
import json
import re
import sys
import time
from datetime import datetime
from urllib.parse import quote

from PIL import Image
from playwright.sync_api import Error as BrowserError
from playwright.sync_api import Page as BrowserPage
from playwright.sync_api import sync_playwright

from experiments.trend_crawl.snaps import shrink
from experiments.trend_crawl.yearly import OUT, YEARS, Log, season

# 특정 옷 이름은 넣지 않는다. 넣으면 그 옷의 비중이 저절로 커진다
WORDS = (
    "겨울 코디", "겨울 데일리룩", "겨울 룩북", "겨울 출근룩", "겨울 데이트룩",
    "11월 코디", "12월 코디", "연말룩 코디", "크리스마스 코디", "일주일 코디 겨울",
    "대학생 겨울 코디", "직장인 겨울 코디", "꾸안꾸 겨울 코디", "여자 겨울 코디",
    "초겨울 코디", "한겨울 코디", "겨울 ootd", "겨울 패션 하울",
)  # fmt: skip
PAUSE = 1.5
# 검색 결과에 적힌 시기로 먼저 거른다. 쇼츠는 시기가 없어 모두 연다
OLD = re.compile(r"([3-9]|1[01])개월 전|([2-9]|\d\d)년 전")
FOUND_JS = """() => [...document.querySelectorAll(
    'ytd-video-renderer a#video-title, a[href^="/shorts/"]')].map(a =>
  [a.href, a.closest('ytd-video-renderer')?.querySelector('#metadata-line')
    ?.innerText || ''])"""


def field(name: str, body: str) -> str:
    found = re.search(rf'"{name}":"((?:[^"\\]|\\.)*)"', body)
    return str(json.loads(f'"{found[1]}"')) if found else ""


def search(page: BrowserPage, word: str) -> list[tuple[str, bool]]:
    page.goto("https://www.youtube.com/results?search_query=" + quote(word))
    page.wait_for_timeout(1500)
    for _ in range(8):
        page.mouse.wheel(0, 6000)
        page.wait_for_timeout(700)
    rows: dict[str, bool] = {}
    for href, when in page.evaluate(FOUND_JS):
        found = re.search(r"(?:v=|shorts/)([\w-]{11})", href)
        if found and not OLD.search(when):
            rows.setdefault(found[1], "/shorts/" in href)
    return list(rows.items())


def scenes(page: BrowserPage, key: str) -> Image.Image | None:
    """YouTube가 영상마다 공개하는 중간 장면 3장. 세로 영상(oar)부터 찾는다."""
    for size in ("oar", "maxres", "hq"):
        answers = [
            page.request.get(f"https://i.ytimg.com/vi/{key}/{size}{n}.jpg")
            for n in (1, 2, 3)
        ]
        if not all(answer.ok for answer in answers):
            continue
        frames = [shrink(answer.body()) for answer in answers]
        sheet = Image.new("RGB", (sum(f.width for f in frames), frames[0].height))
        left = 0
        for frame in frames:
            sheet.paste(frame, (left, 0))
            left += frame.width
        return sheet
    return None


def visit(page: BrowserPage, log: Log, key: str, shorts: bool, word: str) -> bool:
    """봇 확인이 뜨면 False."""
    url = f"https://www.youtube.com/watch?v={key}"
    body = page.request.get(url).text()
    if "로봇이 아님" in body or "not a bot" in body:
        return False
    uploaded = field("uploadDate", body) or field("publishDate", body)
    length = field("lengthSeconds", body)
    if not uploaded or not length:
        return True
    date = datetime.fromisoformat(uploaded)
    if not log.wants(season(date)):
        return True
    sheet = scenes(page, key)
    if sheet is None:
        print("  장면 이미지가 없음", key, flush=True)
        return True
    sheet.save(OUT / f"{log.name}-{key}.jpg")
    likes = field("likeCount", body)
    log.save(
        {
            "url": url,
            "year": date.year,
            "posted_at": uploaded,
            "views": int(field("viewCount", body) or 0),
            "likes": int(likes) if likes.isdigit() else None,
            "tag": word,
            "text": html.unescape(field("title", body)),
            "author": field("channelId", body),
            "shorts": shorts,
            "length": float(length),
            "file": f"{log.name}-{key}.jpg",
        }
    )
    return True


def main(limit: int) -> int:
    log = Log("YouTubeScenes", limit)
    seen = {url[-11:] for url in log.urls}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1000, "height": 720}, locale="ko-KR")
        try:
            for word in (f"{year} {word}" for word in WORDS for year in YEARS):
                if not log.wants(int(word[:4])):
                    continue
                try:
                    found = [row for row in search(page, word) if row[0] not in seen]
                    for key, shorts in found:
                        seen.add(key)
                        time.sleep(PAUSE)
                        if not visit(page, log, key, shorts, word):
                            print("멈춤: 봇 확인", flush=True)
                            return 1
                        if log.full:
                            return 0
                except BrowserError as error:
                    print("건너뜀", str(error).splitlines()[0][:80], flush=True)
                    continue
                print(word, "새 영상", len(found), dict(log.count), flush=True)
        finally:
            browser.close()
            print("끝", dict(log.count), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1])))
