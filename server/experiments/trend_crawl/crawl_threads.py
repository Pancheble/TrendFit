"""Threads 공개 검색에서 글을 모은다. robots.txt가 막으면 아무 페이지도 열지 않는다.

python -m experiments.trend_crawl.crawl_threads
"""

import re
import time
from urllib.parse import quote, unquote, urlsplit

from playwright.sync_api import Error, Page, sync_playwright

from app.trend.collect import permitted
from experiments.trend_crawl.common import Store, queries

HOME = "https://www.threads.com"
PAUSE = 1.5  # 초. 페이지 이동과 스크롤 사이
SCROLLS = 5
POST = re.compile(r"/@[^/]+/post/[^/]+")


class Blocked(Exception):
    """로그인, CAPTCHA, 차단. 우회하지 않고 멈춘다."""


def open_page(page: Page, url: str) -> None:
    if not permitted("Threads", url):
        raise Blocked("robots.txt가 막거나 읽지 못함")
    time.sleep(PAUSE)
    response = page.goto(url, wait_until="domcontentloaded", timeout=25_000)
    status = response.status if response else 0
    if status in (401, 403, 429):
        raise Blocked(f"HTTP {status}")
    path = urlsplit(page.url).path
    captcha = page.locator("[src*=captcha]").count()
    if "/login" in path or "/challenge" in path or captcha:
        raise Blocked("로그인 또는 CAPTCHA 요구")
    if status != 200:
        raise ValueError(f"HTTP {status}")


def search(page: Page, query: str) -> list[str]:
    open_page(page, f"{HOME}/search?q={quote(query)}")
    links = page.locator('a[href*="/post/"]')
    links.first.wait_for(state="attached", timeout=9_000)
    found: dict[str, None] = {}
    for _ in range(SCROLLS):
        before = len(found)
        for href in links.evaluate_all("els => els.map(e => e.getAttribute('href'))"):
            if match := POST.match(urlsplit(href).path):
                found[HOME + match[0]] = None
        if len(found) == before:
            break
        page.mouse.wheel(0, 4_000)
        time.sleep(PAUSE)
    return list(found)


def read(page: Page, url: str) -> tuple[str, str]:
    """(본문, 게시 시각). 첫 time이 원글이고 댓글은 읽지 않는다."""
    open_page(page, url)
    meta = page.locator('meta[property="og:description"]')
    body = meta.get_attribute("content", timeout=9_000) or ""
    when = page.locator("time[datetime]")
    posted_at = (when.first.get_attribute("datetime") or "") if when.count() else ""
    return body, posted_at


def main() -> None:
    store = Store("threads", "Threads")
    # robots.txt가 막으면 브라우저도 띄우지 않는다
    if not permitted("Threads", f"{HOME}/search"):
        store.note("", False, 0, 0, "robots.txt가 막거나 읽지 못함")
        return
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(locale="ko-KR")
        for query in queries():
            if store.full:
                break
            seen = added = 0
            try:
                for url in search(page, query):
                    if store.full:
                        break
                    if url in store.urls:
                        store.add(url, "", "", "", query=query)
                        continue
                    body, posted_at = read(page, url)
                    author = unquote(urlsplit(url).path.split("/")[1])
                    seen += 1
                    added += store.add(
                        url, "", body, posted_at, query=query, author=author
                    )
            except Blocked as error:
                store.note(query, False, seen, added, str(error))
                break
            except (Error, OSError, ValueError) as error:
                store.note(query, False, seen, added, str(error).splitlines()[0])
                continue
            store.note(query, True, seen, added)
        browser.close()


if __name__ == "__main__":
    main()
