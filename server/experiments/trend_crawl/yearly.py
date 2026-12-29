"""작년과 올해 같은 기간의 공개 코디 게시물을 반응 수와 함께 모은다(2026-12-30 시험).

server/에서 `python -m experiments.trend_crawl.yearly TikTok 100`. 숫자는 한 해에 모을
건수다. 게시물 주소에서 날짜를 먼저 읽어 기간 밖의 글은 열지 않는다. 다시 실행하면
이어서 모은다. 로그인하지 않고, 인증 화면이 뜨면 멈춘다. TREND_SOCIAL_INTERACTIVE=1이면
창을 띄워 사람이 직접 인증한다. 이미지는 out/yearly/에만 두고 분석이 끝나면 지운다.
"""

import json
import re
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from os import getenv
from pathlib import Path
from urllib.parse import quote

from playwright.sync_api import Error as BrowserError
from playwright.sync_api import Page as BrowserPage
from playwright.sync_api import sync_playwright

from app.trend.social import PAGES, SELECTORS, links, parse, ready, render
from experiments.trend_crawl.crawl_youtube import Blocked, Browser
from experiments.trend_crawl.snaps import shrink, tiktok_cover

OUT = Path(__file__).parent / "out" / "yearly"
YEARS = (2025, 2026)
FIRST, LAST = (11, 1), (12, 30)  # 올해가 12월 30일까지라 작년도 똑같이 자른다
WORDS = (  # 특정 옷 이름은 넣지 않는다. 넣으면 그 옷의 비중이 저절로 커진다
    "겨울코디",
    "데일리룩",
    "겨울룩",
    "겨울패션",
    "코디추천",
    "출근룩",
    "데이트룩",
    "꾸안꾸룩",
    "연말룩",
    "여자코디",
    "학생코디",
    "오오티디",
    "겨울옷코디",
    "코디",
)
SCROLLS = 25
DELAY = 2.0
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
WATCH_JS = """() => {
  const r = window.ytInitialPlayerResponse;
  const m = r?.microformat?.playerMicroformatRenderer;
  return {status: r?.playabilityStatus?.status, reason: r?.playabilityStatus?.reason,
          date: m?.publishDate, views: r?.videoDetails?.viewCount,
          likes: m?.likeCount, author: r?.videoDetails?.channelId,
          text: r?.videoDetails?.title};
}"""


def posted(url: str) -> datetime:
    """게시물 번호에 들어 있는 게시 시각."""
    key = url.rstrip("/").split("/")[-1]
    if "tiktok.com" in url:
        return datetime.fromtimestamp(int(key) >> 32, UTC)
    number = 0
    for letter in key[:11]:
        number = number * 64 + LETTERS.index(letter)
    return datetime.fromtimestamp(((number >> 23) + 1314220021721) / 1000, UTC)


def season(date: datetime) -> int | None:
    inside = FIRST <= (date.month, date.day) <= LAST
    return date.year if inside and date.year in YEARS else None


def tags(name: str) -> list[str]:
    if name == "Instagram":  # 연도가 붙은 태그 페이지는 비어 있다
        return list(WORDS)
    dated = [f"{word}{year}" for word in WORDS[:2] for year in YEARS]
    dated += [f"{year}{word}" for word in WORDS[:2] for year in YEARS]
    return [*dated, *WORDS]


def number(pattern: str, text: str) -> int | None:
    found = re.search(pattern, text)
    return int(found[1].replace(",", "")) if found else None


def short(pattern: str, text: str) -> int | None:
    """og 설명의 12K, 1.2M 같은 표기."""
    found = re.search(pattern, text, re.IGNORECASE)
    if not found:
        return None
    scale = {"K": 1000, "M": 1_000_000, "만": 10_000, "천": 1000}
    return int(float(found[1].replace(",", "")) * scale.get(found[2].upper(), 1))


class Log:
    def __init__(self, name: str, limit: int) -> None:
        OUT.mkdir(parents=True, exist_ok=True)
        self.name, self.limit = name, limit
        self.path = OUT / f"{name}.jsonl"
        lines = (
            self.path.read_text().rstrip("\n").split("\n") if self.path.exists() else []
        )
        rows = [json.loads(line) for line in lines]
        self.urls = {row["url"] for row in rows}
        self.count = Counter(row["year"] for row in rows)

    def wants(self, year: int | None) -> bool:
        return year is not None and self.count[year] < self.limit

    @property
    def full(self) -> bool:
        return all(self.count[year] >= self.limit for year in YEARS)

    def add(self, page: BrowserPage, cover: str, row: dict[str, object]) -> bool:
        answer = page.request.get(cover) if cover else None
        if not answer or not answer.ok:
            return False
        key = re.split(r"[/=]", str(row["url"]).rstrip("/"))[-1]
        shrink(answer.body()).save(OUT / f"{self.name}-{key}.jpg")
        row["file"] = f"{self.name}-{key}.jpg"
        self.save(row)
        return True

    def save(self, row: dict[str, object]) -> None:
        with self.path.open("a") as out:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
        self.urls.add(str(row["url"]))
        self.count[int(str(row["year"]))] += 1


def listing(page: BrowserPage, name: str, tag: str) -> list[str] | None:
    end = "/" if name == "Instagram" else ""
    first = render(page, PAGES[name][0] + quote(tag) + end, SELECTORS[name])
    if first is None:
        return None
    page.wait_for_timeout(2000)
    found = dict.fromkeys(links(name, first))
    still = 0
    for _ in range(SCROLLS):
        before = len(found)
        page.mouse.wheel(0, 3000)
        page.wait_for_timeout(1200)
        if not ready(page):
            return None
        found.update(dict.fromkeys(links(name, parse(page.content().encode()))))
        still = still + 1 if len(found) == before else 0
        if still == 3:
            break
    return list(found)


def detail(page: BrowserPage, log: Log, url: str, tag: str) -> bool | None:
    """게시물 하나. 막히면 None이다."""
    read = render(page, url, "video, article img")
    if read is None:
        return None
    about = read.meta.get("og:description") or ""
    body = "\n".join(read.scripts)
    if log.name == "TikTok":
        stats = re.search(r'"stats":\{[^}]*\}', body)
        views = number(r'"playCount":"?(\d+)', stats[0] if stats else "")
        likes = number(r'"diggCount":"?(\d+)', stats[0] if stats else "")
    else:
        views = number(r'"(?:ig_play_count|play_count|view_count)":(\d+)', body)
        likes = short(r"([\d.,]+)\s?([KM만천]?) (?:likes|개)", about)
        if likes is None:
            likes = short(r"좋아요 ([\d.,]+)([KM만천]?)", about)
    date = posted(url)
    row: dict[str, object] = {
        "url": url,
        "year": date.year,
        "posted_at": date.isoformat(),
        "views": views,
        "likes": likes,
        "tag": tag,
        "text": about or next((text for text, _ in read.records()), ""),
    }
    cover = read.meta.get("og:image") or tiktok_cover(read.scripts)
    return log.add(page, cover, row)


def social(page: BrowserPage, log: Log) -> int:
    for tag in tags(log.name):
        urls = listing(page, log.name, tag)
        if urls is None:
            print("멈춤: 목록을 열지 못함", tag, flush=True)
            return 1
        years = Counter(season(posted(url)) for url in urls)
        print(tag, "목록", len(urls), dict(years), flush=True)
        for url in urls:
            if url in log.urls or not log.wants(season(posted(url))):
                continue
            time.sleep(DELAY)
            try:
                if detail(page, log, url, tag) is None:
                    print("멈춤: 게시물을 열지 못함", flush=True)
                    return 1
            except BrowserError as error:
                print("건너뜀", str(error).splitlines()[0][:80], flush=True)
        print("  모은 수", dict(log.count), flush=True)
        if log.full:
            break
    return 0


def youtube(page: BrowserPage, log: Log) -> int:
    browser = Browser(page)
    seen = set(log.urls)
    for word in (f"{y} {w}" for w in ("겨울 코디", *WORDS[1:]) for y in YEARS):
        year = int(word[:4])
        if not log.wants(year):
            continue
        browser.open("https://www.youtube.com/results?search_query=" + quote(word))
        for _ in range(5):
            page.wait_for_timeout(1200)
            page.mouse.wheel(0, 4000)
        hrefs = page.locator('a[href*="/watch?v="], a[href^="/shorts/"]').evaluate_all(
            "all => all.map(a => a.href)"
        )
        keys = [re.search(r"(?:v=|shorts/)([\w-]{11})", href) for href in hrefs]
        opened = 0
        for key in dict.fromkeys(found[1] for found in keys if found):
            url = f"https://www.youtube.com/watch?v={key}"
            if url in seen or not log.wants(year):
                continue
            seen.add(url)
            browser.open(url)
            read = page.evaluate(WATCH_JS)
            opened += 1
            if read["status"] != "OK" or not read["date"]:
                if "봇" in (read["reason"] or ""):
                    raise Blocked(read["reason"])
                continue
            date = datetime.fromisoformat(read["date"])
            if not log.wants(season(date)):
                continue
            row: dict[str, object] = {
                "url": url,
                "year": date.year,
                "posted_at": date.isoformat(),
                "views": int(read["views"] or 0),
                "likes": int(read["likes"]) if read["likes"] else None,
                "tag": word,
                "text": read["text"],
                "author": read["author"],
                "shorts": any(f"/shorts/{key}" in href for href in hrefs),
            }
            log.add(page, f"https://i.ytimg.com/vi/{key}/hqdefault.jpg", row)
        print(word, "연 영상", opened, "모은 수", dict(log.count), flush=True)
    return 0


def main(name: str, limit: int) -> int:
    log = Log(name, limit)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=getenv("TREND_SOCIAL_INTERACTIVE") != "1"
        )
        page = browser.new_page(viewport={"width": 1000, "height": 720}, locale="ko-KR")
        try:
            return youtube(page, log) if name == "YouTube" else social(page, log)
        except (Blocked, BrowserError) as error:
            print("멈춤:", str(error).splitlines()[0][:120])
            return 1
        finally:
            browser.close()
            print("끝", name, dict(log.count), flush=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], int(sys.argv[2])))
