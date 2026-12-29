"""추천에 붙이는 논문 목록을 PubMed 기록과 대조한다(#69).

    uv run python -m experiments.cosmetic_papers

기계로 볼 수 있는 것만 본다. 제목, 첫 저자와 저자 수, 학술지, 연도가 같은지, 그리고 우리가
적은 숫자가 초록에 있는지다. 뜻이 맞는지는 초록을 읽어야 안다. 읽은 결과는
docs/algorithms/validation/cosmetic-papers.md에 있다.
"""

import re
import time
import urllib.request
from typing import NamedTuple
from xml.etree import ElementTree

from app.cosmetics.papers import STUDIES, Study

URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&retmode=xml"
BATCH = 20
TAG = re.compile(r"</?\w+>")  # 글자로 남은 <em>
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
WORDS = (
    ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
    + ("ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen")
    + ("seventeen", "eighteen", "nineteen")
)
TENS = ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")


class Record(NamedTuple):
    title: str
    authors: str
    journal: str
    year: str
    abstract: str


def text(node: ElementTree.Element | None) -> str:
    return "" if node is None else "".join(node.itertext())


def parse(article: ElementTree.Element) -> tuple[str, Record]:
    names = [
        f"{text(a.find('LastName'))} {text(a.find('Initials'))}"
        for a in article.findall(".//AuthorList/Author")
        if a.find("LastName") is not None
    ]
    more = f" 외 {len(names) - 1}명" if len(names) > 1 else ""
    date = article.find(".//JournalIssue/PubDate")
    return text(article.find("./MedlineCitation/PMID")), Record(
        title=TAG.sub("", text(article.find(".//ArticleTitle"))).strip().rstrip("."),
        authors=names[0] + more if names else "",
        journal=text(article.find(".//ISOAbbreviation")),
        year=text(date)[:4],
        abstract=" ".join(text(part) for part in article.findall(".//AbstractText")),
    )


def fetch(pmids: list[str]) -> dict[str, Record]:
    found: dict[str, Record] = {}
    for start in range(0, len(pmids), BATCH):
        ids = ",".join(pmids[start : start + BATCH])
        with urllib.request.urlopen(f"{URL}&id={ids}", timeout=60) as answer:
            root = ElementTree.fromstring(answer.read())
        found |= dict(map(parse, root.findall("PubmedArticle")))
        time.sleep(1)  # 열쇠 없이 1초에 3번까지다
    return found


def numbers(said: str) -> set[str]:
    """쉼표와 끝의 0을 뺀 수. 1.0%와 1%를 같게 본다."""
    found = (n.replace(",", "") for n in NUMBER.findall(said))
    return {re.sub(r"\.0+$", "", n) for n in found}


def spelled(abstract: str) -> set[str]:
    """Thirty-six처럼 말로 쓴 수."""
    found = set()
    for word in re.findall(r"[a-z]+(?:-[a-z]+)?", abstract.lower()):
        ten, _, one = word.partition("-")
        if word in WORDS:
            found.add(str(WORDS.index(word)))
        elif ten in TENS and (not one or one in WORDS):
            found.add(
                str((TENS.index(ten) + 2) * 10 + (WORDS.index(one) if one else 0))
            )
    return found


def differences(study: Study, record: Record) -> list[str]:
    """기록과 다른 것. 숫자는 어디서 왔는지 사람이 읽어 봐야 하는 것이다."""
    found = [
        f"{field}: {ours} ≠ {theirs}"
        for field, ours, theirs in (
            ("제목", study.title, record.title),
            ("저자", study.authors, record.authors),
            ("학술지", study.journal, record.journal),
            ("연도", str(study.year), record.year),
        )
        if ours != theirs
    ]
    source = f"{record.title} {record.abstract}".replace("·", ".")
    known = numbers(source) | spelled(source)
    parts = (study.amount, study.who, study.people, study.finding, study.caution)
    said = " ".join(part or "" for part in parts)
    if odd := sorted(numbers(said) - known):
        found.append(f"초록에서 찾지 못한 숫자: {', '.join(odd)}")
    return found


def main() -> None:
    records = fetch(sorted({study.pmid for study in STUDIES}))
    odd = 0
    for study in STUDIES:
        record = records.get(study.pmid)
        found = differences(study, record) if record else ["PubMed에 없는 번호"]
        odd += bool(found)
        for line in found:
            print(f"{study.pmid} {line}")
    print(f"인용 {len(STUDIES)}개 가운데 읽어 볼 것 {odd}개")


if __name__ == "__main__":
    main()
