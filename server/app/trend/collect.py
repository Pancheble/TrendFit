"""패션·뷰티 매체의 RSS를 읽어 중복과 광고를 거르고 저장한다(#63).

바깥을 부르는 곳은 `send` 하나이고, 시험은 그것만 바꾼다. 본문(RSS에 실린 글), 해시태그,
게시 시각, 출처만 저장한다. 쓴 사람을 알 수 있는 값은 저장하기 전에 지운다.
"""

import hashlib
import html
import logging
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from pathlib import Path
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.parse import urljoin
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser

from pydantic import BaseModel
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.trend.datalab import KST
from app.trend.models import CollectedPost

logger = logging.getLogger(__name__)

PATH = Path(__file__).with_name("sources.json")
AGENT = "trend-collector"
TIMEOUT = 10  # 초
MAX_BYTES = 5_000_000
OLD = timedelta(days=30)  # 이보다 먼저 쓴 글은 모으지 않는다
BODY = 5_000  # 글자

AD = re.compile(r"\[(광고|AD|PR|협찬)\]|#광고|#협찬|유료\s?광고|원고료|제공받아")
# 기자 이름, 이메일, 계정 이름. 순서대로 지운다
BYLINES = (
    re.compile(r"\[[^\[\]]{0,30}(기자|에디터)\]"),
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    re.compile(r"@[\w.]+"),
    re.compile(r"[가-힣]{2,4}\s?(기자|에디터)(?![가-힣])"),
)


class Source(BaseModel):
    name: str
    url: str


class SourceFile(BaseModel):
    note: str
    sources: list[Source]


class Post(NamedTuple):
    body: str
    hashtags: list[str]
    posted_at: datetime


def load(path: Path = PATH) -> list[Source]:
    return SourceFile.model_validate_json(path.read_text("utf-8")).sources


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


def digest(post: Post) -> str:
    """제목이 같으면(띄어쓰기, 부호 무시) 같은 글이다. 여러 매체가 같은 보도자료를 낸다."""
    title = re.sub(r"\W", "", post.body.split("\n", 1)[0]).lower()
    return hashlib.sha256(title.encode()).hexdigest()


def run(session: Session, sources: list[Source], now: datetime) -> tuple[int, int]:
    """(읽은 글 수, 거르고 새로 저장한 글 수).

    막히거나 읽지 못한 곳은 다시 부르지 않고 다음 날로 넘긴다.
    """
    read = stored = 0
    for source in sources:
        try:
            if not allowed(source.url):
                logger.warning("%s: robots.txt가 막아 읽지 않음", source.name)
                continue
            status, data = send(source.url)
            if status != 200:
                logger.warning("%s: 응답 %s", source.name, status)
                continue
            posts = list(parse(data))
        except (OSError, HTTPException, ET.ParseError) as error:
            logger.warning("%s: 읽지 못함(%s)", source.name, type(error).__name__)
            continue
        read += len(posts)
        for post in posts:
            if post.posted_at < now - OLD or AD.search(post.body):
                continue
            added = session.scalar(
                insert(CollectedPost)
                .values(digest=digest(post), source=source.name, **post._asdict())
                .on_conflict_do_nothing()
                .returning(CollectedPost.digest)
            )
            stored += added is not None
        session.commit()
    return read, stored
