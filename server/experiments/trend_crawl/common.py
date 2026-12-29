"""출처별 수집기가 함께 쓰는 저장, 중복 제거, 검색어."""

import hashlib
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.trend.collect import clean, when
from experiments.trend_crawl import rules

OUT = Path(__file__).parent / "out"
TARGET = 200
RECENT = timedelta(days=14)
# 규칙 2절. (분류, 기본 검색어 2개, 품목 검색어). 첫 주 분류가 앞에 온다
QUERIES = [
    ("아우터", ["아우터코디", "겨울아우터"], ["패딩", "코트", "재킷", "무스탕"]),
    ("상의", ["상의코디", "니트코디"], ["니트", "가디건", "셔츠", "맨투맨"]),
    ("하의", ["바지코디", "치마코디"], ["데님", "슬랙스", "팬츠", "스커트"]),
    ("립", ["립메이크업", "립추천"], ["틴트", "립스틱", "립글로스", "립밤"]),
    ("헤어스타일", ["헤어스타일", "헤어추천"], ["단발", "레이어드컷", "펌", "염색"]),
    ("전체 착장", ["데일리룩", "룩북"], ["출근룩", "하객룩", "남자코디", "여자코디"]),
    ("원피스", ["원피스코디", "하객룩"], ["원피스", "셔츠원피스", "니트원피스"]),
    ("신발", ["신발코디", "운동화추천"], ["스니커즈", "로퍼", "부츠", "운동화"]),
    ("가방", ["가방코디", "데일리백"], ["숄더백", "토트백", "크로스백"]),
    ("모자", ["모자코디", "비니코디"], ["비니", "볼캡", "버킷햇"]),
    ("기타 액세서리", ["겨울소품", "머플러코디"], ["머플러", "스카프", "주얼리"]),
    (
        "메이크업",
        ["메이크업", "데일리메이크업"],
        ["블러셔", "섀도우", "쿠션", "아이라인"],
    ),
    ("스킨케어", ["스킨케어", "피부관리"], ["세럼", "수분크림", "선크림", "앰플"]),
    ("헤어케어", ["헤어케어", "두피관리"], ["샴푸", "트리트먼트", "헤어오일"]),
]


def queries() -> list[str]:
    """기본 검색어를 먼저, 품목 검색어를 그다음에."""
    basic = [q for _, two, _ in QUERIES for q in two]
    items = [q for _, _, more in QUERIES for q in more]
    return list(dict.fromkeys(basic + items))


def digest(text: str) -> str:
    return hashlib.sha256(re.sub(r"\W", "", text).lower().encode()).hexdigest()[:20]


class Store:
    """out/<slug>.jsonl에 글을 한 줄씩 쌓는다. 다시 실행하면 이어서 모은다."""

    def __init__(self, slug: str, source: str) -> None:
        OUT.mkdir(exist_ok=True)
        (OUT / ".gitignore").write_text("*\n")
        self.path = OUT / f"{slug}.jsonl"
        self.log = OUT / f"{slug}.log.jsonl"
        self.source = source
        self.urls: dict[str, dict[str, object]] = {}
        self.bodies: set[str] = set()
        if self.path.exists():
            for line in self.path.read_text("utf-8").splitlines():
                row = json.loads(line)
                self.urls[row["url"]] = row
                self.bodies.add(row["digest"])

    def __len__(self) -> int:
        return len(self.urls)

    @property
    def full(self) -> bool:
        return len(self) >= TARGET

    def add(
        self,
        url: str,
        title: str,
        body: str,
        posted_at: str,
        *,
        query: str = "",
        author: str = "",
        scope: str = "",
    ) -> bool:
        """새 글이면 저장하고 True. posted_at은 ISO 또는 RSS 날짜, 모르면 빈 문자열."""
        if url in self.urls:
            if query and query not in (found := self.urls[url]["queries"]):  # type: ignore[operator]
                found.append(query)  # type: ignore[attr-defined]
                self._rewrite()
            return False
        title, body = (
            clean(title),
            "\n".join(clean(line) for line in body.splitlines())[:3000],
        )
        key = digest(f"{title}{body}")
        if self.full or not (title or body.strip()) or key in self.bodies:
            return False
        at = when(posted_at) if posted_at else None
        now = datetime.now(UTC)
        if at and at > now:
            at = None
        row: dict[str, object] = {
            "source": self.source,
            "url": url,
            "digest": key,
            "title": title,
            "body": body,
            "posted_at": at.isoformat() if at else "",
            "collected_at": now.isoformat(),
            "recent_14d": bool(at and at >= now - RECENT),
            "author": digest(author) if author else "",
            "scope": scope,
            "queries": [query] if query else [],
            "extracted": rules.extract(title, body),
        }
        self.urls[url] = row
        self.bodies.add(key)
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
        return True

    def _rewrite(self) -> None:
        self.path.write_text(
            "".join(
                json.dumps(r, ensure_ascii=False) + "\n" for r in self.urls.values()
            ),
            "utf-8",
        )

    def note(
        self, query: str, ok: bool, read: int, added: int, message: str = ""
    ) -> None:
        """검색어(또는 목록 쪽)별 조회 기록."""
        entry = {
            "at": datetime.now(UTC).isoformat(),
            "query": query,
            "ok": ok,
            "read": read,
            "added": added,
            "total": len(self),
            "message": message,
        }
        with self.log.open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")
        print(
            self.source,
            query,
            f"읽음 {read} 새로 {added} 누적 {len(self)}",
            message,
            flush=True,
        )
