"""out/*.jsonl을 모아 규칙 6절의 판정을 낸다: `python -m experiments.trend_crawl.report`"""

import json
from collections import defaultdict
from datetime import UTC, datetime

from app.trend.collect import when
from experiments.trend_crawl import rules
from experiments.trend_crawl.common import OUT, RECENT


def sources_of(entry: dict[str, object]) -> dict[str, int]:
    found = entry["sources"]
    assert isinstance(found, dict)
    return found


def main() -> None:
    now = datetime.now(UTC)
    rows = [
        json.loads(line)
        for path in sorted(OUT.glob("*.jsonl"))
        if not path.name.endswith(".log.jsonl")
        for line in path.read_text("utf-8").splitlines()
    ]
    seen: set[str] = set()
    totals: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    # 종류 → 표현 → 출처 → 독립 게시물(같은 작성자는 한 건)
    counts: dict[str, dict[str, dict[str, set[str]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(set))
    )
    names: dict[str, str] = {}
    options: dict[str, set[str]] = defaultdict(set)
    review: dict[str, int] = defaultdict(int)
    for row in rows:
        source = row["source"]
        total = totals[source]
        total["수집"] += 1
        # 지금의 규칙으로 다시 뽑는다
        found = rules.extract(row["title"], row["body"])
        at = when(row["posted_at"]) if row["posted_at"] else None
        if not at:
            total["게시일 없음"] += 1
        elif at >= now - RECENT:
            total["최근 14일"] += 1
        if found["excluded"]:
            total[f"제외: {found['excluded']}"] += 1
            continue
        if not at or at < now - RECENT or row["digest"] in seen:
            continue
        seen.add(row["digest"])
        total["유효"] += 1
        who = row["author"] or row["url"]
        keys = [
            ("품목", i["name"], f"{i['category']} / {i['name']}")
            for i in found["items"]
        ]
        keys += [("스타일", s, s) for s in found["styles"]]
        for outfit in found["outfits"]:
            label = " + ".join(sorted(outfit["items"]))
            keys.append(("조합", label, label))
            # 색을 뺀 구성(규칙 5절 4). 색이 다른 것은 선택지로 남긴다
            base = " + ".join(sorted(rules.colorless(n) for n in outfit["items"]))
            keys.append(("구성", base, base))
            options[rules.same(base)].add(label)
        for kind, key, label in keys:
            key = rules.same(key)
            names.setdefault(key, label)
            counts[kind][key][source].add(who)
        for phrase in found["review"]:
            review[phrase] += 1

    ranked: dict[str, list[dict[str, object]]] = {}
    for kind, entries in counts.items():
        table = []
        for key, sources in entries.items():
            posts = sum(map(len, sources.values()))
            if posts >= 3 and len(sources) >= 2:
                verdict = "반복 확인"
            elif len(sources) == 1 and posts >= 5:
                verdict = "다른 출처 확인 대기"
            else:
                verdict = "발견"
            table.append(
                {
                    "name": names[key],
                    "posts": posts,
                    "sources": {s: len(v) for s, v in sources.items()},
                    "verdict": verdict,
                    **({"options": sorted(options[key])} if kind == "구성" else {}),
                }
            )
        table.sort(
            key=lambda e: (-len(sources_of(e)), -int(str(e["posts"])), str(e["name"]))
        )
        ranked[kind] = table
    result = {
        "made_at": now.isoformat(),
        "sources": totals,
        "ranked": ranked,
        "review": sorted(review.items(), key=lambda kv: -kv[1])[:100],
    }
    (OUT / "report.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), "utf-8"
    )
    for source, total in totals.items():
        print(source, dict(total))
    for kind, table in ranked.items():
        passed = [e for e in table if e["verdict"] == "반복 확인"]
        print(kind, f"전체 {len(table)} / 반복 확인 {len(passed)}")
        for entry in passed[:15]:
            print("  ", entry["name"], entry["posts"], entry["sources"])
            if "options" in entry:
                print("      선택지:", entry["options"])


if __name__ == "__main__":
    main()
