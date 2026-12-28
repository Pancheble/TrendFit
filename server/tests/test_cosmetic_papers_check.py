"""논문 목록을 PubMed와 대조하는 도구가 잘못을 정말 잡는지 본다. 자료는 모두 만든 것이다."""

from xml.etree import ElementTree

from app.cosmetics.papers import Outcome, Study
from experiments.cosmetic_papers import differences, parse

RECORD = """<PubmedArticle><MedlineCitation><PMID>1</PMID><Article>
<Journal><JournalIssue><PubDate><Year>2020</Year></PubDate></JournalIssue>
<ISOAbbreviation>Test J</ISOAbbreviation></Journal>
<ArticleTitle>Urea <i>cream</i> in dry skin.</ArticleTitle>
<Abstract><AbstractText>Thirty-six subjects used 10.0% urea.</AbstractText>
<AbstractText>Scores fell by 1\u00b75 in 1,200 cases.</AbstractText></Abstract>
<AuthorList><Author><LastName>Kim</LastName><Initials>A</Initials></Author>
<Author><LastName>Lee</LastName><Initials>B</Initials></Author></AuthorList>
</Article></MedlineCitation></PubmedArticle>"""
STUDY = Study(
    pmid="1",
    title="Urea cream in dry skin",
    authors="Kim A 외 1명",
    journal="Test J",
    year=2020,
    tested=("Urea",),
    amount="10%",
    form="크림",
    who="피부가 건조한 사람",
    people="36명",
    control=None,
    outcome=Outcome.DIFFERENCE,
    finding="점수가 1.5점 내려갔어요. 모두 1,200번 쟀어요.",
)


def test_기록과_다른_서지_정보와_초록에_없는_숫자를_찾는다() -> None:
    pmid, record = parse(ElementTree.fromstring(RECORD))
    assert pmid == STUDY.pmid
    assert differences(STUDY, record) == []

    assert differences(STUDY._replace(year=2021), record) == ["연도: 2021 ≠ 2020"]
    assert differences(STUDY._replace(title="Urea"), record) == [
        "제목: Urea ≠ Urea cream in dry skin"
    ]
    wrong = STUDY._replace(people="37명", finding="점수가 2.5점 내려갔어요.")
    assert differences(wrong, record) == ["초록에서 찾지 못한 숫자: 2.5, 37"]
