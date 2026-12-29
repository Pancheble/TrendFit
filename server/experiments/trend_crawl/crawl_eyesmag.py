"""아이즈매거진 패션 분류의 최신 기사 제목과 본문을 모은다."""

import json
import sys
import time
from collections import Counter
from urllib.parse import urlsplit

from playwright.sync_api import Error, Page, Route, sync_playwright

from experiments.trend_crawl.common import TARGET, Store

HOST = "https://www.eyesmag.com"
LIST = f"{HOST}/category/fashion/all"
GAP = 1.6  # 페이지 이동(더보기 포함) 사이 초
LINKS = "main article a[href*='/posts/']"

# 새 글은 화면의 본문 문단, 편집 글은 __NEXT_DATA__의 본문(TIPTAP 또는 HTML)을 읽는다.
ARTICLE_JS = """() => {
  const next = document.getElementById('__NEXT_DATA__');
  const props = next ? JSON.parse(next.textContent).props.pageProps : {};
  const post = props.article || props.initialPost;
  if (!post) return null;
  const blocks = root => [...root.querySelectorAll('p,h2,h3,h4,li,blockquote')]
    .filter(e => !e.querySelector('p,li'))
    .map(e => e.textContent.trim()).filter(Boolean);
  let lines = [];
  const shown = document.querySelector('.app-article-body');
  if (props.article) {
    lines = shown ? blocks(shown) : [post.subtitle, ...(post.body || []).flat()];
  } else {
    let doc = null;
    try { doc = JSON.parse(post.content); } catch (e) {}
    if (doc && doc.type === 'doc') {
      const text = n => n.text || (n.type === 'hardBreak' ? '\\n'
        : (n.content || []).map(text).join(''));
      const walk = n => {
        if (n.type === 'paragraph' || n.type === 'heading') lines.push(text(n));
        else (n.content || []).forEach(walk);
      };
      walk(doc);
    } else {
      lines = blocks(new DOMParser().parseFromString(post.content, 'text/html'));
    }
  }
  return {
    title: (post.headline || post.title || '').replace(/\\s+/g, ' '),
    body: lines.filter(l => l && l.trim()).join('\\n'),
    posted: post.publishedAt || '',
    sponsored: String(post.isSponsored).toLowerCase() === 'true',
  };
}"""


class Blocked(Exception):
    pass


def skip_media(route: Route) -> None:
    if route.request.resource_type in ("image", "media", "font"):
        route.abort()
    else:
        route.continue_()


def visit(page: Page, url: str) -> int:
    time.sleep(GAP)
    response = page.goto(url, wait_until="domcontentloaded", timeout=25000)
    status = response.status if response else 0
    title = page.title().lower()
    if status in (401, 403, 429) or any(
        word in title for word in ("captcha", "just a moment", "access denied")
    ):
        raise Blocked(f"HTTP {status} {page.title()}")
    return status


def list_links(page: Page, store: Store, need: int) -> list[str]:
    """최신순 목록에서 아직 저장하지 않은 기사 주소를 need개까지 모은다."""
    visit(page, LIST)
    page.wait_for_timeout(2000)
    page.mouse.wheel(0, 3000)
    page.locator(LINKS).first.wait_for(state="attached", timeout=15000)
    found: dict[str, None] = {}
    stale = clicks = 0
    while True:
        hrefs = page.locator(LINKS).evaluate_all("a => a.map(e => e.href)")
        before = len(found)
        for href in hrefs:
            url = HOST + urlsplit(href).path
            if url not in store.urls:
                found[url] = None
        added = len(found) - before
        store.note(f"목록 더보기 {clicks}회", True, len(hrefs), 0, f"링크 {len(found)}")
        stale = 0 if added or hrefs[-1:] == [] else stale + 1
        if len(found) >= need or stale >= 8:
            return list(found)[:need]
        time.sleep(GAP)
        button = page.get_by_role("button", name="더보기")
        if button.count():
            button.first.click(timeout=10000)
        else:
            page.mouse.wheel(0, -800)
            page.wait_for_timeout(300)
            page.mouse.wheel(0, 20000)
        clicks += 1
        page.wait_for_timeout(1200)


def main() -> None:
    store = Store("eyesmag", "아이즈매거진")
    skipped: Counter[str] = Counter()
    if store.full:
        print("이미 목표 건수를 채움", len(store))
        return
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(locale="ko-KR")
        page.route("**/*", skip_media)
        try:
            urls = list_links(page, store, TARGET - len(store) + 30)
            failures = 0
            for url in urls:
                if store.full:
                    break
                try:
                    status = visit(page, url)
                    row = page.evaluate(ARTICLE_JS) if status == 200 else None
                except Error as error:
                    status, row = 0, None
                    print(str(error).splitlines()[0], flush=True)
                reason = ""
                if row is None:
                    reason = f"읽기 실패(HTTP {status})"
                    failures += 1
                    if failures >= 5:
                        raise Blocked(f"연속 읽기 실패: {url}")
                else:
                    failures = 0
                    if row["sponsored"]:
                        reason = "협찬 표시"
                    elif not row["body"]:
                        reason = "본문 없음"
                added = False
                if not reason and row:
                    added = store.add(
                        url, row["title"], row["body"], row["posted"], scope="본문 전체"
                    )
                    if not added:
                        reason = "중복 본문"
                if reason:
                    skipped[reason] += 1
                store.note(url, row is not None, 1, int(added), reason)
        except (Blocked, Error) as error:
            message = str(error).splitlines()[0]
            store.note("중단", False, 0, 0, message)
            sys.exit(f"중단: {message}")
        finally:
            browser.close()
            print("저장", len(store), "건너뜀", json.dumps(skipped, ensure_ascii=False))


if __name__ == "__main__":
    main()
