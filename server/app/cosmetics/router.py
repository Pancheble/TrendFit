"""화장품 성분 추천 API.

피부 타입은 회원 정보에서 읽지 않고 요청에 든 값만 쓴다. 저장하지 않고, 주소에
남지 않게 본문으로 받는다. 대화 추천(#66)은 `converse`를 도구로 부르면 된다.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.catalog.router import ProductOut
from app.contract import Category
from app.cosmetics.conditions import Change, Conditions, apply
from app.cosmetics.listen import understand
from app.cosmetics.names import TERMS, search, shown
from app.cosmetics.recommend import Found, recommend
from app.cosmetics.skin import RULES
from app.cosmetics.sources import SAMPLE, SOURCES
from app.cosmetics.words import absent, ordered, present
from app.db import SessionDep
from app.shop.router import errors

router = APIRouter(prefix="/cosmetics", tags=["cosmetics"])


class TermOut(BaseModel):
    """조건에 넣을 수 있는 성분이나 묶음."""

    key: str
    name: str
    ingredients: list[str]  # 이 말에 드는 성분의 이름


class IngredientOut(BaseModel):
    raw_name: str  # 적힌 그대로
    name: str | None  # 하나로 묶은 이름. 모르는 이름이면 null
    may_contain: bool


class IngredientSourceOut(BaseModel):
    label: str
    sample: bool  # 지어낸 전성분이다
    url: str | None
    license: str | None
    license_url: str | None
    fetched_on: date | None


class Recommended(BaseModel):
    product: ProductOut
    reasons: list[str]
    ingredients: list[IngredientOut]
    source: IngredientSourceOut


class Recommendation(BaseModel):
    conditions: Conditions
    terms: list[TermOut]  # 조건에 든 성분의 이름
    items: list[Recommended]
    total: int
    unverified: int  # 전성분을 확인하지 못해 뺀 상품 수


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conditions: Conditions = Conditions()  # 앞에서 받은 조건을 그대로 돌려보낸다
    changes: Annotated[list[Change], Field(max_length=20)] = []
    # 사람이 한 말. "알코올도 빼 줘"처럼 이어 말하면 앞의 조건에 더한다
    said: Annotated[str, Field(max_length=200)] = ""
    offset: Annotated[int, Field(ge=0)] = 0  # 이어서 볼 자리


class TurnOut(Recommendation):
    unknown: list[str]  # 모르는 말이거나 너무 많아서 반영하지 않은 것


def term_out(key: str) -> TermOut:
    term = TERMS[key]
    return TermOut(
        key=key,
        name=term.name,
        ingredients=[shown(i) for i in term.ingredients],
    )


def reasons(found: Found, conditions: Conditions) -> list[str]:
    sure = [row for row in found.ingredients if not row.may_contain]
    listed = {row.ingredient for row in sure}
    said = [
        present(TERMS[key], [i for i in TERMS[key].ingredients if i in listed])
        for key in conditions.include
    ]
    said += [absent(TERMS[key]) for key in conditions.exclude]
    if conditions.skin_type:
        rule = RULES[conditions.skin_type]
        anywhere = {row.ingredient for row in found.ingredients}
        skincare = found.product.attributes.category is Category.SKINCARE
        for keys, names, place in (
            (rule.first if skincare else (), listed, "앞"),
            (rule.last, anywhere, "뒤"),
        ):
            terms = [TERMS[key] for key in keys if names & set(TERMS[key].ingredients)]
            if terms:
                said.append(ordered(conditions.skin_type, terms, place))
    return said


def answer(session: Session, conditions: Conditions, offset: int) -> Recommendation:
    result = recommend(session, conditions, offset)
    items = []
    for found in result.items:
        source = SOURCES[found.list.source]
        items.append(
            Recommended(
                product=ProductOut.model_validate(found.product),
                reasons=reasons(found, conditions),
                ingredients=[
                    IngredientOut(
                        raw_name=row.raw_name,
                        name=shown(row.ingredient) if row.ingredient else None,
                        may_contain=row.may_contain,
                    )
                    for row in found.ingredients
                ],
                source=IngredientSourceOut(
                    label=source.label,
                    sample=found.list.source == SAMPLE,
                    url=found.list.source_url,
                    license=source.license,
                    license_url=source.license_url,
                    fetched_on=found.list.fetched_on,
                ),
            )
        )
    return Recommendation(
        conditions=conditions,
        terms=[term_out(k) for k in [*conditions.include, *conditions.exclude]],
        items=items,
        total=result.total,
        unverified=result.unverified,
    )


def converse(
    session: Session, before: Conditions, changes: list[Change], offset: int = 0
) -> TurnOut:
    """앞의 조건에 바뀐 것만 더해 다시 추천한다."""
    applied = apply(before, changes)
    found = answer(session, applied.conditions, offset)
    return TurnOut(**dict(found), unknown=applied.unknown)


@router.get("/ingredients")
def find_ingredients(
    q: Annotated[str, Query(min_length=1, max_length=100)],
) -> list[TermOut]:
    """조건에 넣을 성분을 이름으로 찾는다. 다른 이름이나 옛 이름으로도 찾는다."""
    return [term_out(term.key) for term in search(q)]


@router.post("/recommendations", responses=errors(422))
def recommend_cosmetics(body: Turn, session: SessionDep) -> TurnOut:
    """조건을 고치고 추천한다. 모르는 성분 열쇠가 든 조건은 거절한다."""
    keys = [*body.conditions.include, *body.conditions.exclude]
    if missing := [key for key in keys if key not in TERMS]:
        raise HTTPException(422, f"모르는 성분이에요: {missing[0]}")
    heard = understand(body.said)
    turn = converse(
        session, body.conditions, [*heard.changes, *body.changes], body.offset
    )
    turn.unknown += [TERMS[w].name if w in TERMS else w for w in heard.unknown]
    return turn
