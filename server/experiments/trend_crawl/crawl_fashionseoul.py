"""패션서울 RSS에서 기사 주소를 찾고 기사 페이지의 본문만 읽어 저장한다.

`python -m experiments.trend_crawl.crawl_fashionseoul [저장 상한]`
RSS는 요약만 줘서 본문은 기사 페이지에서 읽는다. 쓴 사람(author, creator)은 읽지 않는다.
"""

import os
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path

from app.trend import collect
from experiments.trend_crawl.common import TARGET, Store

FEED = "https://fashionseoul.com/feed"
DELAY = 1.6  # 초
MAX_PAGES = 100
# python.org 설치본은 인증서 묶음을 못 찾는다. 검증은 켠 채 시스템 묶음을 쓴다
if Path("/etc/ssl/cert.pem").exists():
    os.environ.setdefault("SSL_CERT_FILE", "/etc/ssl/cert.pem")


class Blocked(Exception):
    pass


_send = collect.send
_robots: dict[str, tuple[int, bytes]] = {}
_last = 0.0


def send(url: str) -> tuple[int, bytes]:
    """요청 사이를 띄운다. robots.txt는 한 번만 받는다. 막히면 멈춘다."""
    global _last
    if url in _robots:
        return _robots[url]
    time.sleep(max(0.0, _last + DELAY - time.monotonic()))
    try:
        status, data = _send(url)
    finally:
        _last = time.monotonic()
    if status in (403, 429):
        raise Blocked(f"HTTP {status} {url}")
    if url.endswith("/robots.txt"):
        _robots[url] = (status, data)
    return status, data


collect.send = send  # collect.allowed도 같은 간격을 지킨다

VOID = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "source",
    "track",
    "wbr",
    "param",
}
SKIP_TAGS = {
    "script",
    "style",
    "figure",
    "figcaption",
    "form",
    "iframe",
    "noscript",
    "button",
}
BLOCKS = {
    "p",
    "li",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "div",
    "tr",
    "blockquote",
    "br",
}
# 여기부터는 공유 버튼, 배너, 신청 폼이다
END_CLASSES = ("mashsb-container", "stream-item-below-post-content", "wf-buyer-cta")


class Body(HTMLParser):
    """div.entry-content 안의 글자. 본문 중간 배너(stream-item)는 뺀다."""

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[tuple[str, bool]] = []  # (태그, 건너뛰는가)
        self.parts: list[str] = []
        self.found = False
        self.done = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        classes = dict(attrs).get("class") or ""
        if not self.found:
            if tag == "div" and "entry-content" in classes.split():
                self.found = True
                self.stack.append((tag, False))
            return
        if self.done:
            return
        if any(end in classes for end in END_CLASSES):
            self.done = True
            return
        if tag in BLOCKS:
            self.parts.append("\n")
        if tag not in VOID:
            skip = self.stack[-1][1] or tag in SKIP_TAGS or "stream-item" in classes
            self.stack.append((tag, skip))

    def handle_endtag(self, tag: str) -> None:
        if not self.found or self.done or tag in VOID:
            return
        for at in range(len(self.stack) - 1, -1, -1):
            if self.stack[at][0] == tag:
                del self.stack[at:]
                break
        if tag in BLOCKS:
            self.parts.append("\n")
        if not self.stack:
            self.done = True

    def handle_data(self, data: str) -> None:
        if self.found and not self.done and not self.stack[-1][1]:
            self.parts.append(data)

    def text(self) -> str:
        lines = (" ".join(line.split()) for line in "".join(self.parts).split("\n"))
        return "\n".join(line for line in lines if line)


def entries(data: bytes) -> list[tuple[str, str, str]]:
    """RSS 항목의 (link, title, pubDate). 다른 값은 읽지 않는다."""
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ET.ParseError("DTD가 든 XML은 읽지 않는다")
    return [
        (
            (item.findtext("link") or "").strip(),
            (item.findtext("title") or "").strip(),
            (item.findtext("pubDate") or "").strip(),
        )
        for item in ET.fromstring(data).iter("item")
    ]


def article(url: str) -> str:
    """기사 본문. 읽지 않았거나 못 찾으면 이유를 담아 ValueError."""
    if not url.startswith("https://fashionseoul.com/"):
        raise ValueError("다른 사이트 주소")
    if not collect.allowed(url):
        raise ValueError("robots.txt 차단")
    status, data = send(url)
    if status != 200:
        raise ValueError(f"HTTP {status}")
    page = data.decode("utf-8", "replace")
    parser = Body()
    parser.feed(page)
    if not parser.found:
        if "captcha" in page.lower() or "cf-challenge" in page:
            raise Blocked(f"CAPTCHA {url}")
        raise ValueError("본문 영역 없음")
    if not (body := parser.text()):
        raise ValueError("본문 글자 없음")
    return body


def crawl(limit: int) -> None:
    store = Store("fashionseoul", "패션서울")
    skipped: Counter[str] = Counter()
    failures = 0  # 이어진 접속 실패
    try:
        for number in range(1, MAX_PAGES + 1):
            if len(store) >= limit:
                break
            url = FEED if number == 1 else f"{FEED}?paged={number}"
            label = f"rss paged={number}"
            if not collect.allowed(url):
                store.note(label, False, 0, 0, "robots.txt 차단")
                break
            status, data = send(url)
            if status != 200:
                store.note(label, False, 0, 0, f"HTTP {status}")
                break
            found = entries(data)
            if not found:
                store.note(label, False, 0, 0, "항목 없음")
                break
            added = 0
            reasons: Counter[str] = Counter()
            for link, title, posted in found:
                if len(store) >= limit:
                    break
                if link in store.urls:
                    reasons["이미 저장"] += 1
                    continue
                try:
                    body = article(link)
                except ValueError as error:
                    reasons[str(error)] += 1
                    continue
                except (OSError, HTTPException) as error:
                    reasons[f"접속 실패 {type(error).__name__}"] += 1
                    failures += 1
                    if failures >= 5:
                        raise Blocked("접속 실패가 5번 이어짐") from error
                    continue
                failures = 0
                if store.add(link, title, body, posted):
                    added += 1
                else:
                    reasons["본문 중복"] += 1
            skipped += reasons
            store.note(label, True, len(found), added, str(dict(reasons) or ""))
    except (Blocked, OSError, HTTPException, ET.ParseError) as error:
        store.note("stop", False, 0, 0, f"{type(error).__name__}: {error}")
    print("끝", len(store), "건너뜀", dict(skipped), flush=True)


if __name__ == "__main__":
    crawl(min(int(sys.argv[1]), TARGET) if len(sys.argv) > 1 else TARGET)
