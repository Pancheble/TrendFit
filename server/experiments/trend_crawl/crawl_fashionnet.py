"""패션넷 공개 트렌드 전망 목록에서 제목과 게시일을 모은다. 본문은 읽지 않는다."""

import html
import re
import ssl
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser

from experiments.trend_crawl.common import Store

ROOT = "https://www.fashionnet.or.kr"
BOARD = ROOT + "/trend/trend-forecast/"
CATEGORIES = ["style", "color", "fabric", "pre-trend", "big-idea"]
AGENT = "Mozilla/5.0 (compatible; TrendFitResearch)"
PAUSE = 1.6
# python.org 파이썬은 시스템 인증서를 읽지 않는다. 검증은 끄지 않는다
SYSTEM_CA = Path("/etc/ssl/cert.pem")
TLS = ssl.create_default_context(cafile=SYSTEM_CA if SYSTEM_CA.exists() else None)
ROW = re.compile(
    r'<a href="(?P<url>[^"]+)" class="tit">(?P<title>.*?)</a>\s*'
    r'<div class="date">\s*(?P<date>\d{4}\.\d{2}\.\d{2})?\s*</div>',
    re.DOTALL,
)
BLOCKED = re.compile(r"captcha|cf-chl|challenge-platform", re.IGNORECASE)


class Blocked(RuntimeError):
    """차단, CAPTCHA, 로그인 요구. 우회하지 않고 멈춘다."""


def fetch(url: str) -> str:
    time.sleep(PAUSE)
    request = Request(url, headers={"User-Agent": AGENT})
    with urlopen(request, timeout=30, context=TLS) as reply:
        if "login" in reply.url:
            raise Blocked(f"로그인 화면으로 이동: {reply.url}")
        return str(reply.read().decode("utf-8", "replace"))


def run() -> None:
    store = Store("fashionnet", "패션넷")
    robots = RobotFileParser()
    robots.parse(fetch(ROOT + "/robots.txt").splitlines())
    for category in CATEGORIES:
        seen: set[str] = set()
        page = 0
        while not store.full:
            page += 1
            url = f"{BOARD}?fn_category={category}&paged={page}"
            label = f"{category} {page}쪽"
            if not robots.can_fetch(AGENT, url):
                store.note(label, False, 0, 0, "robots.txt가 막음")
                return
            try:
                text = fetch(url)
            except HTTPError as error:
                store.note(label, False, 0, 0, f"HTTP {error.code}")
                if error.code == 404:
                    break
                return
            except (Blocked, OSError) as error:
                store.note(label, False, 0, 0, str(error))
                return
            rows = [m for m in ROW.finditer(text) if m["url"] not in seen]
            if not rows:
                if BLOCKED.search(text):
                    store.note(label, False, 0, 0, "차단 또는 CAPTCHA 화면")
                    return
                store.note(label, True, 0, 0, "더 없음")
                break
            added = 0
            for row in rows:
                seen.add(row["url"])
                added += store.add(
                    row["url"],
                    html.unescape(row["title"]),
                    "",
                    (row["date"] or "").replace(".", "-"),
                    query=category,
                    scope="목록 제목·날짜",
                )
            dates = sorted(row["date"] for row in rows if row["date"])
            span = f"{dates[0]}~{dates[-1]}" if dates else "날짜 없음"
            store.note(label, True, len(rows), added, span)
        if store.full:
            break


if __name__ == "__main__":
    run()
