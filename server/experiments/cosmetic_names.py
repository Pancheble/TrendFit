"""성분 이름을 맞게 묶었는지 실제 전성분으로 확인한다(#68).

    uv run python -m experiments.cosmetic_names 덤프.jsonl.gz

Open Beauty Facts 덤프를 읽기만 한다. 우리 사전을 우리 사전으로 재지 않으려고 두 가지를
따로 본다. 결과는 docs/algorithms/COSMETICS.md에 있다.

- **다른 분류와 대조**: Open Beauty Facts가 스스로 붙인 성분 분류와 우리가 묶은 이름이
  같은 성분을 가리키는지 본다. 이름이 다른 짝만 사람이 읽게 남긴다.
- **뺀 성분이 든 제품**: 뺀 조건으로 나올 제품의 포장 글에서 그 낱말을 직접 찾는다.
  있으면 조건을 어긴 것이다.
"""

import argparse
import gzip
import json
import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any, NamedTuple

from app.cosmetics.names import INGREDIENTS, TERMS, match, read
from app.cosmetics.parse import key

# 사전과 묶음의 규칙(dictionary.py)을 쓰지 않고 따로 적은 낱말이다
WORDS = {
    "fragrances": r"parfum|fragranc|perfume|profumo|\baroma\b|flavou?r|linalool"
    r"|limonene|geraniol|citral|coumarin|eugenol|citronell",
    "parabens": r"parab[eé]n",
    "sulfates": r"(laur|coco|myreth|pareth|cetearyl|ceth)[\w\- ]{0,14}(?<!metho)sul(f|ph)at",
    "silicones": r"methicon|siloxan|siloxy|dimeticon|silicon(?!e? di| ferment)",
    "alcohols": r"(?:^|[,;:.(/]\s*)(?:sd )?"
    r"(?<!benzyl\. )(?:alcohol|alcool|ethanol|isopropyl alcohol|isopropanol)\b(?! \w+yl)",
    "retinoids": r"\bretin(ol|yl|al\b)",
    "vitamin_c": r"ascorb",
    "vitamin_e": r"tocopher|tocofer",
    "hyaluronics": r"hyaluron|hialuron",
    "ceramides": r"ceramid",
    "panthenols": r"panthen",
    "aha": r"\b(glycolic|lactic|mandelic|malic|tartaric) acid",
    "cica": r"centella|madecass|asiatic(?!um)",
    "iron_oxides": r"iron oxide|774(89|91|92|99)",
}
E_NUMBER = re.compile(r"e\d+[a-z]*")


class Checked(NamedTuple):
    pairs: Counter[tuple[str, str]]  # (우리 이름, 저쪽 분류) → 나온 수
    shown: Counter[str]  # 묶음 → 뺐을 때 나오는 제품 수
    broken: list[tuple[str, str]]  # (묶음, 그 낱말이 든 포장 글)


def lines(path: Path) -> Iterator[dict[str, Any]]:
    opened = gzip.open if path.suffix == ".gz" else open
    with opened(path, "rt", encoding="utf-8") as rows:
        for row in rows:
            if '"ingredients_text"' in row:
                yield json.loads(row)


def classified(found: list[dict[str, Any]] | None) -> Iterator[tuple[str, str]]:
    """저쪽이 아는 성분의 (적힌 이름, 분류). 괄호 안의 성분까지 본다."""
    for item in found or []:
        if item.get("is_in_taxonomy") == 1 and item.get("text"):
            yield item["text"].replace("_", ""), item["id"].split(":", 1)[1]
        yield from classified(item.get("ingredients"))


def check(products: Iterator[dict[str, Any]]) -> Checked:
    words = {group: re.compile(said, re.IGNORECASE) for group, said in WORDS.items()}
    members = {group: set(TERMS[group].ingredients) for group in WORDS}
    pairs: Counter[tuple[str, str]] = Counter()
    shown: Counter[str] = Counter()
    broken = []
    known: dict[str, str | None] = {}
    for product in products:
        for name, theirs in classified(product.get("ingredients")):
            if name not in known:
                known[name] = match(name)
            if ours := known[name]:
                pairs[ours, theirs] += 1
        text = product["ingredients_text"] or ""
        found = {row.ingredient for row in read(text)}
        if not found or None in found:
            continue  # 모르는 이름이 섞이면 뺄 성분이 있는 조건에서는 나오지 않는다
        flat = " ".join(text.split())
        for group, said in words.items():
            if not found & members[group]:
                shown[group] += 1
                if said.search(flat):
                    broken.append((group, flat))
    return Checked(pairs, shown, broken)


def differs(ours: str, theirs: str) -> bool:
    """이름도 다르고 식품첨가물 번호도 아닌 짝."""
    item = INGREDIENTS.get(ours)
    names = (ours, item.korean, *item.aliases) if item else (ours,)
    plain = {key(re.sub(r"\([^()]*\)", " ", name)) for name in names}
    return key(theirs) not in plain and not E_NUMBER.fullmatch(theirs)


def main() -> None:
    parser = argparse.ArgumentParser(description="성분 이름을 맞게 묶었는지 확인한다")
    parser.add_argument("dump", type=Path)
    result = check(lines(parser.parse_args().dump))
    odd = {pair: n for pair, n in result.pairs.items() if differs(*pair)}
    print(f"두 분류가 함께 아는 이름: {sum(result.pairs.values()):,}개")
    print(f"  이름이 다른 짝: {len(odd)}가지, {sum(odd.values()):,}개")
    for (ours, theirs), count in sorted(odd.items(), key=lambda row: -row[1]):
        print(f"    {count:>5} {ours} / {theirs}")
    print("빼면 나오는 제품과, 그중 포장 글에 그 말이 있는 것")
    wrong = Counter(group for group, _ in result.broken)
    for group, count in result.shown.items():
        print(f"  {TERMS[group].name}: {count:,}개, {wrong[group]}개")
    for group, text in result.broken[:20]:
        print(f"    {TERMS[group].name}: {text[:200]}")


if __name__ == "__main__":
    main()
