"""SNS와 패션·뷰티 매체의 RSS를 읽어 중복과 광고를 거르고 저장한다(#63).

Bluesky와 RSS는 send로, Instagram과 TikTok은 social 모듈에서 읽는다. 본문, 해시태그,
게시 시각, 출처만 저장한다. 쓴 사람을 알 수 있는 값은 저장하기 전에 지운다.
"""

import argparse
import hashlib
import html
import json
import logging
import os
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from pathlib import Path
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser

from playwright.sync_api import Error as BrowserError
from pydantic import BaseModel
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import get_engine
from app.trend import social
from app.trend.datalab import KST
from app.trend.models import CollectedPost

logger = logging.getLogger(__name__)

PATH = Path(__file__).with_name("sources.json")
AGENT = "trend-collector"
TIMEOUT = 10  # 초
MAX_BYTES = 5_000_000
BLUESKY = "https://api.bsky.app/xrpc/app.bsky.feed.searchPosts"
OLD = timedelta(days=30)  # Bluesky와 RSS 보관 기간
BODY = 5_000  # 글자

AD = re.compile(r"\[(광고|AD|PR|협찬)\]|#광고|#협찬|유료\s?광고|원고료|제공받아")
SOCIAL_AD = re.compile(
    r"#(?:ad|sponsored|paidpartnership|pr)\b|수익성\s*링크|쿠폰팩|할인\s*쿠폰|할인링크|수익 일부",
    re.IGNORECASE,
)
INSTAGRAM_BYLINE = re.compile(
    r"^.*?\b(?:likes?|comments?)\s*[-–]\s*[^:]+:\s*", re.IGNORECASE
)
URL = re.compile(r"https?://\S+", re.IGNORECASE)
# 기자 이름, 이메일, 계정 이름. 순서대로 지운다
BYLINES = (
    re.compile(r"\[[^\[\]]{0,30}(기자|에디터)\]"),
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    re.compile(r"@[\w.-]+"),
    re.compile(r"[가-힣]{2,4}\s?(기자|에디터)(?![가-힣])"),
)


class Source(BaseModel):
    name: str
    url: str


class Sources(BaseModel):
    note: str
    bluesky: list[str]  # SNS에서 찾는 검색어
    social_tags: list[str] = []
    sources: list[Source]  # 매체의 RSS


class Post(NamedTuple):
    body: str
    hashtags: list[str]
    posted_at: datetime


def load(path: Path = PATH) -> Sources:
    return Sources.model_validate_json(path.read_text("utf-8"))


def send(url: str) -> tuple[int, bytes]:
    request = Request(url, headers={"User-Agent": AGENT})
    try:
        with urlopen(request, timeout=TIMEOUT) as response:
            return response.status, response.read(MAX_BYTES)
    except HTTPError as error:
        with error:
            return error.code, b""


def allowed(url: str) -> bool:
    """robots.txt가 이 주소를 읽어도 된다고 하는가. 없으면 된다고 본다."""
    status, data = send(urljoin(url, "/robots.txt"))
    if status in (404, 410):
        return True
    if status != 200:
        return False
    rules = RobotFileParser()
    rules.parse(data.decode("utf-8", "replace").splitlines())
    return rules.can_fetch(AGENT, url)


def clean(text: str) -> str:
    text = html.unescape(re.sub(r"<[^>]*>", " ", html.unescape(text)))
    for byline in BYLINES:
        text = byline.sub(" ", text)
    return " ".join(text.split())


def when(text: str) -> datetime | None:
    try:
        found = parsedate_to_datetime(text)
    except ValueError:
        try:
            found = datetime.fromisoformat(text)
        except ValueError:
            return None
    # 시간대가 없는 곳은 한국 매체다
    return found if found.tzinfo else found.replace(tzinfo=KST)


def parse(data: bytes) -> Iterator[Post]:
    """RSS의 글. 글마다 쓴 사람(author, creator)은 읽지 않는다."""
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ET.ParseError("DTD가 든 XML은 읽지 않는다")
    for item in ET.fromstring(data).iter("item"):
        fields: dict[str, str] = {}
        categories = []
        for child in item:
            tag = child.tag.rsplit("}", 1)[-1]
            text = (child.text or "").strip()
            if tag == "category":
                categories.append(clean(text))
            else:
                fields[tag] = text
        posted_at = when(fields.get("pubDate") or fields.get("date") or "")
        title = clean(fields.get("title", ""))
        if not title or posted_at is None:
            continue
        # 본문 전체(content:encoded)를 주면 그것을, 아니면 요약을 쓴다
        text = fields.get("encoded") or fields.get("description", "")
        body = f"{title}\n{clean(text)}"[:BODY]
        # FASHION 같은 대문자 말은 매체의 구역 이름이다
        tags = [c for c in categories if c and not re.fullmatch(r"[A-Z &]+", c)]
        tags += re.findall(r"#(\w+)", body)
        yield Post(body, list(dict.fromkeys(tags)), posted_at)


def parse_bluesky(data: bytes) -> Iterator[Post]:
    """Bluesky 검색 결과. 쓴 사람(author)과 글 주소(uri)는 읽지 않는다."""
    for found in json.loads(data)["posts"]:
        record = found["record"]
        posted_at = when(record.get("createdAt", ""))
        body = clean(record.get("text", ""))[:BODY]
        if body and posted_at:
            tags = list(dict.fromkeys(re.findall(r"#(\w+)", body)))
            yield Post(body, tags, posted_at)


def social_post(text: str, posted_at: datetime | None) -> Post | None:
    if not posted_at or AD.search(text) or SOCIAL_AD.search(text):
        return None
    text = INSTAGRAM_BYLINE.sub("", text)
    body = clean(URL.sub(" ", text)).strip('"')[:BODY]
    if not re.search(r"\w", body):
        return None
    return Post(body, list(dict.fromkeys(re.findall(r"#(\w+)", body))), posted_at)


def social_records(name: str, tags: list[str]) -> Iterator[tuple[str, str]]:
    folder = os.getenv("TREND_SOCIAL_HTML")
    if folder:
        for path in sorted((Path(folder) / name.lower()).glob("*.html")):
            with path.open("rb") as file:
                yield from social.parse(file.read(MAX_BYTES)).records()
    if os.getenv(f"TREND_CRAWL_{name.upper()}") == "1" and tags:
        yield from social.crawl(name, tags)


def digest(post: Post) -> str:
    """제목이 같으면(띄어쓰기, 부호 무시) 같은 글이다. 여러 매체가 같은 보도자료를 낸다."""
    title = re.sub(r"\W", "", post.body.split("\n", 1)[0]).lower()
    return hashlib.sha256(title.encode()).hexdigest()


def store(session: Session, name: str, posts: list[Post], now: datetime) -> int:
    """광고와 오래된 글을 빼고, 처음 보는 글을 저장한 수."""
    stored = 0
    for post in posts:
        if post.posted_at > now or AD.search(post.body):
            continue
        if name not in social.PAGES and post.posted_at < now - OLD:
            continue
        added = session.scalar(
            insert(CollectedPost)
            .values(digest=digest(post), source=name, **post._asdict())
            .on_conflict_do_nothing()
            .returning(CollectedPost.digest)
        )
        stored += added is not None
    session.commit()
    return stored


def fetch(
    name: str, url: str, parser: Callable[[bytes], Iterator[Post]]
) -> list[Post] | None:
    """한 곳을 한 번 읽는다. 막히거나 읽지 못하면 None이고 다시 부르지 않는다."""
    try:
        status, data = send(url)
        if status != 200:
            logger.warning("%s: 응답 %s", name, status)
            return None
        return list(parser(data))
    except (
        OSError,
        HTTPException,
        ET.ParseError,
        ValueError,
        KeyError,
        TypeError,
    ) as error:
        logger.warning("%s: 읽지 못함(%s)", name, type(error).__name__)
        return None


def permitted(name: str, url: str) -> bool:
    try:
        if allowed(url):
            return True
    except (OSError, HTTPException) as error:
        logger.warning("%s: 읽지 못함(%s)", name, type(error).__name__)
        return False
    logger.warning("%s: robots.txt가 막아 읽지 않음", name)
    return False


def collect_social(session: Session, tags: list[str], now: datetime) -> tuple[int, int]:
    read = stored = 0
    for name in social.PAGES:
        received: list[Post] = []
        missing_dates = 0
        try:
            for text, date in social_records(name, tags):
                read += 1
                if not date:
                    missing_dates += 1
                    continue
                post = social_post(text, when(date))
                if post:
                    received.append(post)
                if len(received) >= social.PER_TAG:
                    stored += store(session, name, received, now)
                    received.clear()
        except (
            OSError,
            HTTPException,
            ValueError,
            RecursionError,
            BrowserError,
        ) as error:
            logger.warning("%s: 읽지 못함(%s)", name, type(error).__name__)
        if missing_dates:
            logger.warning("%s: 게시 시각을 확인하지 못한 글 %d개", name, missing_dates)
        if received:
            stored += store(session, name, received, now)
    return read, stored


def run(session: Session, listed: Sources, now: datetime) -> tuple[int, int]:
    """(읽은 글 수, 거르고 새로 저장한 글 수). SNS를 먼저 읽는다."""
    session.execute(
        delete(CollectedPost).where(
            CollectedPost.posted_at < now - OLD,
            CollectedPost.source.not_in(tuple(social.PAGES)),
        )
    )
    session.commit()
    read, stored = collect_social(session, listed.social_tags, now)
    if listed.bluesky and permitted("Bluesky", BLUESKY):
        for query in listed.bluesky:
            # ponytail: 검색어마다 최신 100건만 본다. 다음 쪽은 로그인해야 준다
            asked = urlencode(
                {"q": query, "lang": "ko", "limit": 100, "sort": "latest"}
            )
            posts = fetch("Bluesky", f"{BLUESKY}?{asked}", parse_bluesky)
            if posts is None:
                break  # 막혔으면 남은 검색어도 묻지 않는다
            read += len(posts)
            stored += store(session, "Bluesky", posts, now)
    for source in listed.sources:
        if not permitted(source.name, source.url):
            continue
        posts = fetch(source.name, source.url, parse)
        if posts is not None:
            read += len(posts)
            stored += store(session, source.name, posts, now)
    return read, stored


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    os.environ["TREND_SOCIAL_INTERACTIVE"] = "1"
    parser = argparse.ArgumentParser(
        description="Instagram과 TikTok을 보이는 브라우저에서 수집한다."
    )
    parser.add_argument("tags", nargs="*", default=load().social_tags)
    args = parser.parse_args()
    for platform in social.PAGES:
        os.environ[f"TREND_CRAWL_{platform.upper()}"] = "1"
    with Session(get_engine()) as session:
        read, saved = collect_social(session, args.tags, datetime.now(UTC))
        print(f"읽은 글 {read}개, 새로 저장한 글 {saved}개")
