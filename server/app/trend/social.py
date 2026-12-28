"""공개 SNS 페이지의 게시물만 읽는다. 브라우저에서 공개된 글의 본문과 게시 시각을 찾는다."""

import json
import logging
import os
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit

from playwright.sync_api import Page as BrowserPage
from playwright.sync_api import (
    Route,
    sync_playwright,
)
from playwright.sync_api import TimeoutError as BrowserTimeout

logger = logging.getLogger(__name__)

PAGES = {
    "Instagram": ("https://www.instagram.com/popular/", r"/(?:p|reel)/[\w-]+/?"),
    "TikTok": ("https://www.tiktok.com/tag/", r"/@[^/]+/video/\d+/?"),
}

PER_TAG = 60
CHALLENGE = re.compile(
    r"drag the slider|fit the puzzle|퍼즐을|슬라이더를|보안 인증", re.IGNORECASE
)
SELECTORS = {
    "Instagram": 'a[href*="/reel/"], a[href*="/p/"]',
    "TikTok": 'a[href*="/video/"]',
}
DETAIL_SELECTORS = {
    "Instagram": "time[datetime]",
    "TikTok": 'time[datetime], script[type="application/ld+json"], #SIGI_STATE, #__UNIVERSAL_DATA_FOR_REHYDRATION__',
}


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []
        self.meta: dict[str, str] = {}
        self.scripts: list[str] = []
        self.in_json = False
        self.times: list[str] = []
        self.taken_at: set[int] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        fields = dict(attrs)
        if tag == "a" and (href := fields.get("href")):
            self.links.append(href)
        if tag == "time" and (date := fields.get("datetime")):
            self.times.append(date)
        if tag == "meta" and (key := fields.get("property")):
            self.meta[key] = fields.get("content") or ""
        if tag == "script":
            self.in_json = fields.get("type") in (
                "application/ld+json",
                "application/json",
            ) or fields.get("id") in {
                "__UNIVERSAL_DATA_FOR_REHYDRATION__",
                "SIGI_STATE",
            }

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self.in_json = False

    def handle_data(self, data: str) -> None:
        if self.in_json:
            self.scripts.append(data)

    def records(self) -> Iterator[tuple[str, str]]:
        """(본문, ISO 게시 시각). 게시물과 상관없는 프로필·댓글은 건너뛴다."""
        found = False
        for script in self.scripts:
            try:
                data = json.loads(script)
            except (ValueError, RecursionError):
                continue
            for record in records(data, self.taken_at):
                found = True
                yield record
        if not found:
            date = self.meta.get("article:published_time")
            if not date and len(self.taken_at) == 1:
                date = datetime.fromtimestamp(
                    next(iter(self.taken_at)), UTC
                ).isoformat()
            if not date and len(self.times) == 1:
                date = self.times[0]
            if date:
                yield self.meta.get("og:description", ""), date


def records(data: object, taken_at: set[int]) -> Iterator[tuple[str, str]]:
    pending = [data]
    while pending:
        item = pending.pop()
        if isinstance(item, list):
            pending.extend(reversed(item))
        elif isinstance(item, dict):
            timestamp = item.get("taken_at")
            if isinstance(timestamp, int) and 0 < timestamp < 4102444800:
                taken_at.add(timestamp)
                caption = item.get("caption")
                if isinstance(caption, dict) and isinstance(caption.get("text"), str):
                    yield (
                        caption["text"],
                        datetime.fromtimestamp(timestamp, UTC).isoformat(),
                    )
                    continue
            if item.get("@type") in (
                "VideoObject",
                "SocialMediaPosting",
                "ImageObject",
            ):
                text = (
                    item.get("articleBody")
                    or item.get("caption")
                    or item.get("description")
                )
                date = item.get("datePublished") or item.get("uploadDate")
                if isinstance(text, str) and isinstance(date, str):
                    yield text, date
            elif "taken_at_timestamp" in item and "edge_media_to_caption" in item:
                try:
                    text = item["edge_media_to_caption"]["edges"][0]["node"]["text"]
                    date = datetime.fromtimestamp(int(item["taken_at_timestamp"]), UTC)
                except (
                    IndexError,
                    KeyError,
                    ValueError,
                    TypeError,
                    OverflowError,
                    OSError,
                ):
                    continue
                if isinstance(text, str):
                    yield text, date.isoformat()
            elif "video" in item and isinstance(item.get("desc"), str):
                try:
                    date = datetime.fromtimestamp(int(item["createTime"]), UTC)
                except (KeyError, ValueError, TypeError, OverflowError, OSError):
                    continue
                yield item["desc"], date.isoformat()
            else:
                pending.extend(reversed(list(item.values())))


def parse(data: bytes) -> Page:
    page = Page()
    page.feed(data.decode("utf-8", "replace"))
    page.close()
    return page


def urls(name: str, tags: list[str]) -> Iterator[str]:
    base, _ = PAGES[name]
    for tag in dict.fromkeys(tags):
        if tag.isidentifier():
            yield base + quote(tag) + ("/" if name == "Instagram" else "")


def links(name: str, page: Page) -> Iterator[str]:
    base, pattern = PAGES[name]
    for href in page.links:
        try:
            url = urlsplit(urljoin(base, href))
        except ValueError:
            continue
        if (
            url.scheme == "https"
            and url.netloc == urlsplit(base).netloc
            and re.fullmatch(pattern, url.path)
        ):
            yield url._replace(query="", fragment="").geturl()


def block_media(route: Route) -> None:
    if route.request.resource_type == "media":
        route.abort()
    else:
        route.continue_()


def ready(page: BrowserPage) -> bool:
    prompt = page.get_by_text(CHALLENGE).first
    if not prompt.is_visible():
        return True
    if os.getenv("TREND_SOCIAL_INTERACTIVE") != "1":
        logger.warning("게시물 목록 대신 인증 화면이 표시됨")
        return False
    page.bring_to_front()
    logger.warning(
        "브라우저에서 직접 인증해 주세요. 완료되면 같은 페이지에서 수집을 계속합니다."
    )
    try:
        prompt.wait_for(state="hidden", timeout=300_000)
    except BrowserTimeout:
        logger.warning("인증 대기 시간 초과")
        return False
    return True


def render(browser_page: BrowserPage, url: str, selector: str) -> Page | None:
    response = browser_page.goto(url, wait_until="domcontentloaded", timeout=15000)
    if not response or response.status >= 400:
        logger.warning("페이지 응답 %s", response.status if response else "없음")
        return None
    if not ready(browser_page):
        return None
    try:
        browser_page.locator(selector).first.wait_for(state="attached", timeout=6000)
    except BrowserTimeout:
        pass  # 구조화 데이터만 있는 경우도 읽는다.
    if not ready(browser_page):
        return None
    return parse(browser_page.content().encode())


def crawl(name: str, tags: list[str]) -> Iterator[tuple[str, str]]:
    """공개 태그 목록에서 링크를 모아 게시물별 본문과 시각을 확인한다."""
    interactive = os.getenv("TREND_SOCIAL_INTERACTIVE") == "1"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=not interactive)
        try:
            page = browser.new_page(service_workers="block")
            page.route("**/*", block_media)
            yield from read_pages(page, name, tags)
        finally:
            browser.close()


def more_links(page: BrowserPage, name: str, listing: Page) -> list[str] | None:
    targets = dict.fromkeys(links(name, listing))
    if not targets:
        return []
    cards = page.locator(SELECTORS[name])
    for _ in range(5):
        if len(targets) >= PER_TAG:
            break
        count = cards.count()
        try:
            cards.last.scroll_into_view_if_needed(timeout=2000)
            page.mouse.wheel(0, 1200)
            cards.nth(count).wait_for(state="attached", timeout=3500)
        except BrowserTimeout:
            if not ready(page):
                return None
        previous = len(targets)
        targets.update(dict.fromkeys(links(name, parse(page.content().encode()))))
        if len(targets) == previous:
            break
    return list(targets)[:PER_TAG]


def read_pages(
    page: BrowserPage, name: str, tags: list[str]
) -> Iterator[tuple[str, str]]:
    visited: set[str] = set()
    for url in urls(name, tags):
        listing = render(page, url, SELECTORS[name])
        if listing is None:
            return
        posts = list(listing.records())
        if posts:
            yield from posts[:PER_TAG]
            continue
        targets = more_links(page, name, listing)
        if targets is None:
            return
        if not targets:
            logger.warning("%s: 태그 페이지에서 게시물을 찾지 못함", name)
            continue
        logger.info("%s: 태그 게시물 %d개", name, len(targets))
        for target in targets:
            if target in visited:
                continue
            visited.add(target)
            try:
                detail = render(page, target, DETAIL_SELECTORS[name])
            except BrowserTimeout:
                logger.warning("%s: 게시물 응답 시간 초과", name)
                continue
            if detail is None:
                return
            posts = list(detail.records())
            if posts:
                yield from posts
            else:
                yield "", ""
