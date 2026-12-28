"""추천 이유에 붙일 논문을 찾는다. papers.py에 있는 것만 돌려준다.

지금은 성분으로 찾는다. LLM이 생겨 검색으로 바꾸면(#66) `find`만 바꾸면 된다. 그때도
화면에 나가는 문장은 논문과 대조한 것이어야 한다.
"""

from collections.abc import Collection

from app.cosmetics.names import Term
from app.cosmetics.papers import STUDIES, Outcome, Study

# 차이가 없었던 연구가 뒤로 밀려 보이지 않는 일이 없게 앞에 둔다
ORDER = (Outcome.NONE, Outcome.MIXED, Outcome.DIFFERENCE, Outcome.RATE)


def find(term: Term, listed: Collection[str]) -> list[Study]:
    """이 말에 드는 성분의 논문. 상품에 든 바로 그 성분을 쓴 것이 앞에 온다."""
    found = [
        study
        for study in STUDIES
        if term.key in study.about or not set(term.ingredients).isdisjoint(study.tested)
    ]
    return sorted(
        found,
        key=lambda study: (
            set(listed).isdisjoint(study.tested),
            ORDER.index(study.outcome),
        ),
    )
