"""YouTube 검색 결과와 영상 페이지에서 제목과 설명을 모은다. 로그인하지 않는다.

`python -m experiments.trend_crawl.crawl_youtube`. 다시 실행하면 이어서 모은다.
CAPTCHA, 403/429, 동의 화면, 봇 확인이 나오면 우회하지 않고 멈춘다.
"""

import json
import re
import sys
import time
from urllib.parse import parse_qs, quote, urlsplit

from playwright.sync_api import Error, Page, Response, Route, sync_playwright

from experiments.trend_crawl.common import TARGET, Store, queries

# 업로드 날짜: 이번 주, 유형: 동영상. sp=CAI(업로드 날짜순)는 오래된 글이 섞여 온다
SEARCH = "https://www.youtube.com/results?search_query={}&sp=EgQIAxAB"
PAUSE = 3.0
# 검색어마다 새로 저장할 최대 건수. 기본 검색어 28개로 분류를 고르게 덮는다
CAPS = (7, 7, 15)  # (첫 바퀴 기본, 품목, 모자랄 때 둘째 바퀴)
BASIC = 28
BOT = re.compile(r"봇|로봇|\bbot\b|captcha|unusual traffic", re.IGNORECASE)

VIDEO_JS = """() => {
  const r = window.ytInitialPlayerResponse;
  const meta = s => document.querySelector(s)?.content || "";
  return {
    status: r?.playabilityStatus?.status || "",
    reason: r?.playabilityStatus?.reason || "",
    id: r?.videoDetails?.videoId || "",
    body: r?.videoDetails?.shortDescription || "",
    author: r?.videoDetails?.channelId || r?.videoDetails?.author || "",
    title: meta('meta[property="og:title"]'),
    date: meta('meta[itemprop="datePublished"]'),
  };
}"""


class Blocked(Exception):
    pass


class Browser:
    def __init__(self, page: Page) -> None:
        self.page = page
        self.last = 0.0
        self.refused = ""
        page.route("**/*", self._route)
        page.on("response", self._watch)

    def _route(self, route: Route) -> None:
        request = route.request
        host = urlsplit(request.url).hostname or ""
        if (
            request.resource_type in ("media", "image", "font")
            or host.endswith("googlevideo.com")
            or urlsplit(request.url).path.startswith("/api/timedtext")
        ):
            route.abort()
        else:
            route.continue_()

    def _watch(self, response: Response) -> None:
        host = urlsplit(response.url).hostname or ""
        if host.endswith("youtube.com") and response.status in (403, 429):
            self.refused = f"HTTP {response.status} {urlsplit(response.url).path}"

    def check(self) -> None:
        if self.refused:
            raise Blocked(self.refused)
        parts = urlsplit(self.page.url)
        if (parts.hostname or "").startswith(("consent.", "accounts.")):
            raise Blocked(f"동의 또는 로그인 화면: {parts.hostname}")
        if parts.path.startswith("/sorry") or (parts.hostname or "").endswith(
            "google.com"
        ):
            raise Blocked(f"CAPTCHA 화면: {parts.hostname}{parts.path}")
        if self.page.locator(
            "ytd-consent-bump-v2-lightbox tp-yt-paper-dialog:visible"
        ).count():
            raise Blocked("동의 화면")

    def open(self, url: str) -> None:
        time.sleep(max(0.0, PAUSE - (time.monotonic() - self.last)))
        try:
            self.page.goto(url, wait_until="domcontentloaded", timeout=25000)
        finally:
            self.last = time.monotonic()
        self.check()

    def search(self, query: str) -> list[str]:
        self.open(SEARCH.format(quote(query)))
        try:
            self.page.wait_for_selector("ytd-video-renderer", timeout=15000)
        except Error:
            self.check()
            return []
        self.page.wait_for_timeout(2000)
        self.check()
        hrefs = self.page.locator(
            'ytd-video-renderer a#video-title[href*="/watch?v="]'
        ).evaluate_all("els => els.map(e => e.href)")
        ids = [parse_qs(urlsplit(h).query).get("v", [""])[0] for h in hrefs]
        return [f"https://www.youtube.com/watch?v={i}" for i in dict.fromkeys(ids) if i]

    def video(self, url: str) -> dict[str, str]:
        self.open(url)
        found: dict[str, str] = self.page.evaluate(VIDEO_JS)
        if BOT.search(found["reason"]):
            raise Blocked(f"봇 확인: {found['reason']}")
        if found["status"] != "OK" or not url.endswith("=" + found["id"]):
            raise ValueError(found["reason"] or found["status"] or "영상 정보 없음")
        return found


def collect(browser: Browser, store: Store) -> None:
    words = queries()
    plan = [(q, CAPS[0] if i < BASIC else CAPS[1]) for i, q in enumerate(words)]
    done = set()
    if store.log.exists():
        rows = map(json.loads, store.log.read_text("utf-8").splitlines())
        done = {row["query"] for row in rows if row["ok"]}
    plan = [(q, cap) for q, cap in plan if q not in done]
    plan += [(q, CAPS[2]) for q in words]
    seen: set[str] = set()
    failures = 0
    for query, cap in plan:
        if store.full:
            return
        read = added = 0
        errors: list[str] = []
        try:
            urls = browser.search(query)
            for url in urls:
                if store.full or added >= cap:
                    break
                if url in store.urls:
                    store.add(url, "", "", "", query=query)
                    continue
                if url in seen:
                    continue
                seen.add(url)
                try:
                    video = browser.video(url)
                except (Error, ValueError) as error:
                    errors.append(str(error).splitlines()[0][:80])
                    failures += 1
                    if failures >= 8:
                        raise Blocked(f"연속 실패 8번: {errors[-1]}") from error
                    continue
                failures = 0
                read += 1
                added += store.add(
                    url,
                    video["title"],
                    video["body"],
                    video["date"],
                    query=query,
                    author=video["author"],
                    scope="제목+설명",
                )
        except Blocked as error:
            store.note(query, False, read, added, f"중단: {error}")
            raise
        except Error as error:
            store.note(query, False, read, added, str(error).splitlines()[0])
            continue
        message = "; ".join(errors) if urls else "검색 결과 없음"
        store.note(query, bool(urls), read, added, message)


def main() -> None:
    store = Store("youtube", "YouTube")
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch()
        page = chromium.new_page(locale="ko-KR")
        try:
            collect(Browser(page), store)
        except Blocked as error:
            print("중단:", error, flush=True)
            sys.exit(1)
        finally:
            chromium.close()
    print("끝", len(store), "/", TARGET)


if __name__ == "__main__":
    main()
