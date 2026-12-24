"""코디 조합 실험(#67)의 짧은 점검. 실험 전체는 CI에서 돌리지 않는다."""

from itertools import product as every
from random import Random

from sqlalchemy.orm import Session
from test_compose import FULL, some

from app.contract import Category
from app.outfit.compose import RESULTS, score
from experiments.outfit_beam import (
    BEAMS,
    NO_LOOK_AHEAD,
    every_score,
    fill,
    measure,
    options_of,
    pricey,
    tight,
)


def test_빠르게_모두_계산한_점수가_앱의_점수와_같다() -> None:
    rng = Random(5)
    [pinned] = some(rng, Category.OUTER, 1)
    candidates = {part: some(rng, part, 4) for part in FULL[1:]}
    budget = 200_000

    slow = [
        score([pinned, *items])
        for items in every(*candidates.values())
        if pinned.price + sum(item.price for item in items) <= budget
    ]

    fast = every_score(pinned, candidates, budget)
    assert len(fast) == len(slow) > 0
    assert all(abs(a - b) < 1e-8 for a, b in zip(fast, slow, strict=True))


def test_가상_사용자로_재면_모든_방법의_결과가_나온다(session: Session) -> None:
    persons, sparse = fill(session, 1)
    mine = options_of(session, persons[0])

    for options in (mine, pricey(mine), sparse):
        pinned = options[Category.BOTTOM][0]
        rest = {part: options[part] for part in (Category.TOP, Category.SHOES)}
        for budget in (None, tight(pinned, rest)):
            case = measure(pinned, rest, budget)

            assert 1 <= case["벌 수"] <= RESULTS
            assert 0 < case["조합 수"] <= 20 * 20
            for way in (*map(str, BEAMS), NO_LOOK_AHEAD):
                lost, place = case[way]
                assert (lost > 0) == (place > 1)
            # 부위가 둘뿐이면 50벌을 남기는 것은 모두 보는 것과 같다
            assert case["50"] == (0.0, 1)
