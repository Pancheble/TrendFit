"""마리끌레르 코리아 패션·뷰티 RSS를 쪽 번호로 넘기며 200건을 모은다.

`python -m experiments.trend_crawl.crawl_marieclaire`. RSS가 본문 전체를 주므로
기사 페이지는 읽지 않는다. 쓴 사람(author, creator)은 읽지 않는다.
"""

import os
import re
import time
import xml.etree.ElementTree as ET
from collections import Counter
from http.client import HTTPException

from app.trend import collect
from experiments.trend_crawl.common import TARGET, Store

FEEDS = {
    "패션": "https://www.marieclairekorea.com/category/fashion/feed/",
    "뷰티": "https://www.marieclairekorea.com/category/beauty/feed/",
}
DELAY = 1.6  # 초. 요청 사이
MAX_PAGES = 40  # 분류마다
ENCODED = "{http://purl.org/rss/1.0/modules/content/}encoded"
# 끼워 넣은 SNS 글은 기사 본문이 아니다. 화보는 본문이 사진 설명에 있어 남긴다
NOT_BODY = re.compile(
    r"<(script|style|blockquote|iframe)\b.*?</\1>", re.DOTALL | re.IGNORECASE
)
BLOCK_END = re.compile(r"</(p|h[1-6]|li|div|tr|figcaption)>|<br\s*/?>", re.IGNORECASE)
# 사진 출처만 있는 줄, 삽입 코드의 찌꺼기
NOISE = re.compile(r"(ⓒ|©|@).{0,40}|브랜드 제공|/\*.*\*/\s*(-->)?|-->")


class Blocked(Exception):
    pass


def paragraphs(content: str) -> str:
    """문단마다 한 줄. 코디 조합 추출이 줄을 착장 경계로 본다."""
    text = BLOCK_END.sub("\n", NOT_BODY.sub(" ", content))
    lines = (collect.clean(part) for part in text.split("\n"))
    return "\n".join(line for line in lines if line and not NOISE.fullmatch(line))


def request(url: str) -> tuple[int, bytes]:
    time.sleep(DELAY)
    status, data = collect.send(url)
    if status in (403, 429):
        raise Blocked(f"응답 {status}: {url}")
    return status, data


def read_page(
    store: Store, scope: str, data: bytes, skipped: Counter[str]
) -> tuple[int, int]:
    """(RSS 항목 수, 새로 저장한 수)."""
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ET.ParseError("RSS가 아니거나 DTD가 든 응답(CAPTCHA인지 확인)")
    items = list(ET.fromstring(data).iter("item"))
    added = 0
    for item in items:
        if store.full or count(store, scope) >= quota(store, scope):
            break
        url = (item.findtext("link") or "").strip()
        # 제목과 게시일은 collect.parse와 같은 방식으로 읽는다
        feed = ET.Element("rss")
        feed.append(item)
        post = next(collect.parse(ET.tostring(feed)), None)
        if not url or post is None:
            skipped["주소·제목·게시일 없음"] += 1
            continue
        if url in store.urls:
            skipped["같은 주소"] += 1
            continue
        body = paragraphs(item.findtext(ENCODED) or "")
        if not body:
            skipped["본문 전체 없음"] += 1
            continue
        title = collect.clean(item.findtext("title") or "")
        if store.add(url, title, body, post.posted_at.isoformat(), scope=scope):
            added += 1
        else:
            skipped["같은 본문"] += 1
    return len(items), added


def count(store: Store, scope: str) -> int:
    return sum(row["scope"] == scope for row in store.urls.values())


done: set[str] = set()


def quota(store: Store, scope: str) -> int:
    """절반씩. 다른 분류가 바닥나면 남은 몫을 채운다."""
    others = [name for name in FEEDS if name != scope]
    return TARGET - count(store, others[0]) if others[0] in done else TARGET // 2


def main() -> None:
    # 파이썬에 든 인증서 목록에 이 사이트의 루트가 없다. 검증은 켠 채 시스템 목록을 쓴다
    if os.path.exists("/etc/ssl/cert.pem"):
        os.environ.setdefault("SSL_CERT_FILE", "/etc/ssl/cert.pem")
    store = Store("marieclaire", "마리끌레르 코리아")
    skipped: Counter[str] = Counter()
    try:
        for scope, url in FEEDS.items():
            time.sleep(DELAY)
            if not collect.allowed(url):
                done.add(scope)
                store.note(scope, False, 0, 0, "robots.txt가 막아 읽지 않음")
        page = 1
        while not store.full and len(done) < len(FEEDS) and page <= MAX_PAGES:
            for scope, url in FEEDS.items():
                if scope in done or store.full:
                    continue
                if count(store, scope) >= quota(store, scope):
                    continue
                status, data = request(url if page == 1 else f"{url}?paged={page}")
                if status != 200:
                    done.add(scope)
                    store.note(f"{scope} {page}쪽", False, 0, 0, f"응답 {status}")
                    continue
                read, added = read_page(store, scope, data, skipped)
                if not read:
                    done.add(scope)
                store.note(f"{scope} {page}쪽", True, read, added)
            if all(count(store, s) >= quota(store, s) for s in FEEDS if s not in done):
                break
            page += 1
    except (Blocked, OSError, HTTPException, ET.ParseError) as error:
        store.note("중단", False, 0, 0, f"{type(error).__name__}: {error}")

    rows = list(store.urls.values())
    print("저장", len(rows), {scope: count(store, scope) for scope in FEEDS})
    print("최근 14일", sum(bool(row["recent_14d"]) for row in rows))
    print("게시일 없음", sum(not row["posted_at"] for row in rows))
    print("저장 때 건너뜀", dict(skipped))
    reasons = Counter(
        row["extracted"]["excluded"]  # type: ignore[index]
        for row in rows
        if row["extracted"]["excluded"]  # type: ignore[index]
    )
    print("저장했지만 집계 제외", dict(reasons))


if __name__ == "__main__":
    main()
