"""RSS 수집, 후보 뽑기, 검색량 확인. 매체와 데이터랩만 가짜로 바꾼다."""

import json
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_trends import FakeDatalab, fake, flat, listed, risen

from app.trend import batch, collect, router, social
from app.trend.collect import Source, Sources
from app.trend.extract import candidates
from app.trend.models import CollectedPost, FoundKeyword

__all__ = ["fake"]  # test_trends의 가짜 데이터랩을 그대로 쓴다

SOURCE = Source(name="시험 매체", url="https://media.test/feed")


def feed(*items: tuple[str, str], days: int = 1) -> bytes:
    at = format_datetime(datetime.now(UTC) - timedelta(days=days))
    body = "".join(
        f"<item><title>{title}</title><description>{text}</description>"
        f"<author>writer@media.test</author><pubDate>{at}</pubDate>"
        "<category>FASHION</category><category>겨울아우터</category></item>"
        for title, text in items
    )
    return f"<rss><channel>{body}</channel></rss>".encode()


def serve(
    monkeypatch: pytest.MonkeyPatch, data: bytes, status: int = 200, robots: str = ""
) -> list[str]:
    asked: list[str] = []

    def send(url: str) -> tuple[int, bytes]:
        asked.append(url)
        if url.endswith("robots.txt"):
            return 200, robots.encode()
        return status, data

    monkeypatch.setattr(collect, "send", send)
    return asked


def gather(session: Session) -> tuple[int, int]:
    listed = Sources(note="", bluesky=[], sources=[SOURCE])
    return collect.run(session, listed, datetime.now(UTC))


def test_중복과_광고를_거르고_쓴_사람은_저장하지_않는다(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(
        monkeypatch,
        feed(
            ("퍼 재킷의 계절", "[매체 홍길동 기자] 올겨울 #퍼재킷 @writer_1"),
            ("퍼 재킷의  계절!", "같은 보도자료"),
            ("[광고] 립 신상", "원고료를 받았습니다"),
        ),
    )

    assert gather(session) == (3, 1)
    assert gather(session) == (3, 0)

    [post] = session.scalars(select(CollectedPost)).all()
    assert post.hashtags == ["겨울아우터", "퍼재킷"]
    for name in ("홍길동", "writer"):
        assert name not in post.body
    assert {c.name for c in CollectedPost.__table__.columns} == {
        "digest",
        "source",
        "body",
        "hashtags",
        "posted_at",
    }


def test_오래된_글은_모으지_않는다(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(monkeypatch, feed(("퍼 재킷", "지난 글"), days=40))

    assert gather(session) == (1, 0)


def test_막히면_다시_부르지_않는다(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = serve(monkeypatch, b"", status=429)

    assert gather(session) == (0, 0)
    assert len(asked) == 2  # robots.txt 한 번, 피드 한 번


def test_robots가_막으면_읽지_않는다(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = serve(monkeypatch, b"", robots="User-agent: *\nDisallow: /")

    assert gather(session) == (0, 0)
    assert asked == ["https://media.test/robots.txt"]


def test_두_글_이상에_나온_꾸민_이름이_후보다() -> None:
    posts: list[tuple[str, list[str]]] = [
        ("올겨울 퍼 재킷을 입는다. 다양한 코트", []),
        ("퍼재킷, 그리고 발마칸 코트", []),
        ("발마칸 코트의 귀환", []),
    ]

    assert candidates(posts, []) == ["발마칸 코트", "퍼 재킷"]
    assert candidates(posts, ["발마칸코트"]) == ["퍼 재킷"]


def test_검색량으로_확인된_후보만_트렌드에_올라간다(
    session: Session,
    client: TestClient,
    fake: FakeDatalab,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    serve(
        monkeypatch,
        feed(
            ("발마칸 코트 유행", "퍼 재킷도"),
            ("다시 발마칸 코트", "그리고 퍼 재킷"),
        ),
    )
    gather(session)
    monkeypatch.setattr(router, "load", list)
    fake.answers = {"발마칸 코트": risen(), "퍼 재킷": flat()}

    assert batch.discover(session, []) == (["발마칸 코트", "퍼 재킷"], 1)

    assert set(listed(client)) == {"발마칸 코트"}
    assert session.scalars(select(FoundKeyword.name)).all() == ["발마칸 코트"]
    assert client.get("/api/trends/발마칸 코트/graph").status_code == 200


def sns(*texts: str) -> bytes:
    at = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    posts = [
        {
            "uri": "at://did:plc:someone/post/1",
            "author": {"handle": "someone.bsky.social"},
            "record": {"text": text, "createdAt": at},
        }
        for text in texts
    ]
    return json.dumps({"posts": posts}).encode()


def test_SNS_글도_쓴_사람_없이_모은다(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(monkeypatch, sns("@some-one.bsky.social 발마칸 코트 샀다 #겨울코디"))
    listed = Sources(note="", bluesky=["코트", "코디"], sources=[])

    assert collect.run(session, listed, datetime.now(UTC)) == (2, 1)

    [post] = session.scalars(select(CollectedPost)).all()
    assert post.source == "Bluesky"
    assert post.body == "발마칸 코트 샀다 #겨울코디"
    assert post.hashtags == ["겨울코디"]


def test_SNS가_막히면_남은_검색어를_묻지_않는다(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = serve(monkeypatch, b"", status=429)
    listed = Sources(note="", bluesky=["코트", "코디"], sources=[])

    assert collect.run(session, listed, datetime.now(UTC)) == (0, 0)
    assert len(asked) == 2  # robots.txt 한 번, 검색 한 번


def test_태그_페이지에서_게시물을_찾아_후보를_확인한다(
    session: Session, monkeypatch: pytest.MonkeyPatch, fake: FakeDatalab
) -> None:
    now = datetime.now(UTC)
    monkeypatch.setenv("TREND_CRAWL_INSTAGRAM", "1")
    monkeypatch.setenv("TREND_CRAWL_TIKTOK", "1")
    calls: list[str] = []

    def render(page: object, url: str, selector: str) -> social.Page:
        calls.append(url)
        if "/popular/" in url:
            return social.parse(
                b'<a href="https://other.test/p/abc/"></a>'
                b'<a href="/reel/abc/?tracking=1"></a><a href="/reel/abc/"></a>'
            )
        if url.endswith("/reel/abc/"):
            return social.parse(
                (
                    '<meta property="og:description" content="1K likes, 10 comments - writer on December 1: 발마칸 코트 #겨울코디 @writer">'
                    f'<script type="application/json">{{"taken_at":{int(now.timestamp())}}}</script>'
                    '<time datetime="2020-01-01T00:00:00Z"></time>'
                    '<time datetime="2020-01-02T00:00:00Z"></time>'
                ).encode()
            )
        assert "/tag/" in url
        videos: list[dict[str, object]] = [
            {
                "desc": text,
                "createTime": int(now.timestamp()),
                "video": {},
                "author": "writer",
            }
            for text in ("발마칸 코트 #겨울코디", "다시 발마칸 코트", "발마칸 코트 #AD")
        ]
        return social.parse(
            f'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">{json.dumps(videos)}</script>'.encode(),
        )

    monkeypatch.setattr(social, "render", render)
    monkeypatch.setattr(
        social,
        "more_links",
        lambda page, name, listing: list(social.links(name, listing)),
    )
    monkeypatch.setattr(
        social, "crawl", lambda name, tags: social.read_pages(Mock(), name, tags)
    )
    sources = Sources(note="", bluesky=[], sources=[], social_tags=["코디"])
    assert collect.run(session, sources, now) == (4, 2)
    assert len(calls) == 3
    assert collect.run(session, sources, now) == (4, 0)
    posts = session.scalars(select(CollectedPost)).all()
    assert {post.source for post in posts} == {"Instagram", "TikTok"}
    assert all("writer" not in post.body for post in posts)
    fake.answers = {"발마칸 코트": risen()}
    assert batch.discover(session, []) == (["발마칸 코트"], 1)


def test_차단된_출처는_멈추고_다른_출처는_읽는다(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TREND_CRAWL_INSTAGRAM", "1")
    monkeypatch.setenv("TREND_CRAWL_TIKTOK", "1")
    calls: list[str] = []

    def render(page: object, url: str, selector: str) -> None:
        calls.append(url)

    monkeypatch.setattr(social, "render", render)
    monkeypatch.setattr(
        social,
        "more_links",
        lambda page, name, listing: list(social.links(name, listing)),
    )
    monkeypatch.setattr(
        social, "crawl", lambda name, tags: social.read_pages(Mock(), name, tags)
    )
    sources = Sources(note="", bluesky=[], sources=[], social_tags=["코디", "패션"])
    assert collect.run(session, sources, datetime.now(UTC)) == (0, 0)
    assert len(calls) == 2


def test_저장한_HTML을_네트워크_없이_읽는다(
    session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("TREND_SOCIAL_HTML", str(tmp_path))
    folder = tmp_path / "instagram"
    folder.mkdir()
    now = datetime.now(UTC)
    (folder / "post.html").write_text(
        f'<meta property="article:published_time" content="{now.isoformat()}">'
        '<meta property="og:description" content="퍼 재킷 #코디">',
        encoding="utf-8",
    )
    sources = Sources(note="", bluesky=[], sources=[])
    assert collect.run(session, sources, now) == (1, 1)


def test_오래된_인스타그램과_틱톡_글은_다음_배치에도_남는다(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    old = now - timedelta(days=90)
    sources = Sources(note="", bluesky=[], sources=[], social_tags=["니트"])
    monkeypatch.setattr(
        collect,
        "social_records",
        lambda name, tags: [(f"{name} #니트", old.isoformat())],
    )
    assert collect.run(session, sources, now) == (2, 2)
    assert collect.run(session, sources, now + timedelta(days=1)) == (2, 0)
    posts = session.scalars(select(CollectedPost)).all()
    assert {post.source for post in posts} == {"Instagram", "TikTok"}
    assert all(post.posted_at == old for post in posts)


def test_인증이_끝나면_같은_브라우저에서_계속한다(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = Mock()
    prompt = page.get_by_text.return_value.first
    prompt.is_visible.return_value = True
    monkeypatch.setenv("TREND_SOCIAL_INTERACTIVE", "1")
    assert social.ready(page)
    page.bring_to_front.assert_called_once()
    prompt.wait_for.assert_called_once_with(state="hidden", timeout=300_000)
    monkeypatch.delenv("TREND_SOCIAL_INTERACTIVE")
    assert not social.ready(page)


def test_스크롤로_추가된_링크를_중복없이_읽는다() -> None:
    page = Mock()
    listing = social.parse(b'<a href="/reel/one/"></a>')
    page.content.return_value = '<a href="/reel/one/"></a><a href="/reel/two/"></a>'
    assert social.more_links(page, "Instagram", listing) == [
        "https://www.instagram.com/reel/one/",
        "https://www.instagram.com/reel/two/",
    ]
