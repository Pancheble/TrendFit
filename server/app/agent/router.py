"""대화로 상품과 화장품을 찾고 코디 부르기. 앞에서 말한 조건에 바뀐 것만 반영하고 다시 찾는다.

조건은 화면이 들고 있다가 늘 함께 보낸다. 서버는 한 말도 조건도 저장하지 않고, 주소에
남지 않게 본문으로 받는다. 로그인하지 않아도 된다. 로그인했으면 코디를 고를 때와 상품의
순서에 취향을 쓰지만, 조건을 읽는 해석기에는 취향도 누구인지도 넘기지 않는다.
답하기(talk.py)를 켰을 때만 답하는 LLM에 취향 요약을 넘긴다.

찾기는 말로 찾기(search/router.py)를 그대로 부른다. 그래서 등록된 상품만 나오고,
종류와 색과 가격은 DB의 지금 값으로 다시 거른다. 코디는 outfit.py가, 화장품은
cosmetics.py가 부른다.
"""

from datetime import datetime
from functools import partial
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent import cosmetics, limit, listen, outfit, talk
from app.agent.change import (
    FIELDS,
    LISTS,
    NOTHING,
    SAME,
    Group,
    OutfitConditions,
    Tool,
)
from app.agent.cosmetics import ChatCosmetics
from app.agent.listen import Heard, understand
from app.agent.outfit import ChatOutfit
from app.catalog.router import ProductDetail, ProductOut, get_product
from app.cosmetics.conditions import Conditions
from app.cosmetics.names import TERMS
from app.db import SessionDep
from app.reco import personal
from app.reco.profile import Profile
from app.search.reader import LONGEST, SearchConditions
from app.search.router import SearchIn, SearchOut, look
from app.shop.auth import OptionalUser

router = APIRouter(prefix="/agent", tags=["agent"])

# 상품을 거르는 조건. 나머지는 순서에만 쓰여서 풀어도 상품이 늘지 않는다
HARD = (Group.PRICE, Group.COLOR, Group.TYPE)


class ChatIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # 비어 있으면 읽지 않고 받은 조건으로 찾기만 한다. 칩을 지우거나 조건을 풀 때 쓴다
    said: Annotated[str, Field(max_length=LONGEST)] = ""
    # 앞에서 받은 것을 그대로 돌려보낸다
    conditions: SearchConditions = NOTHING
    outfit: OutfitConditions = OutfitConditions()
    cosmetics: Conditions = Conditions()
    tool: Tool = Tool.PRODUCTS  # 지금 하던 일. "20만 원 이하로"가 어느 쪽인지 가른다
    offset: Annotated[int, Field(ge=0, le=10_000)] = 0
    # 더 볼 때 앞쪽에서 받은 것을 그대로 돌려보낸다. 그사이의 행동으로 순서가 바뀌면 같은
    # 상품이 또 나오거나 빠진다
    ranked_at: AwareDatetime | None = None
    # 화면에 보이는 상품. "이 바지"를 여기서 찾는다
    shown: Annotated[list[UUID], Field(max_length=500)] = []
    pick: UUID | None = None  # 화면에서 눌러 고정한 상품. 한 말 없이 코디를 부른다

    @field_validator("conditions")
    @classmethod
    def once(cls, conditions: SearchConditions) -> SearchConditions:
        """같은 값을 되풀이해 끝없이 긴 조건을 보내지 못하게 한다."""
        for name in LISTS:
            values = getattr(conditions, name)
            if len(values) != len(set(values)):
                raise ValueError("같은 값이 두 번 있어요")
        return conditions

    @field_validator("cosmetics")
    @classmethod
    def known_terms(cls, conditions: Conditions) -> Conditions:
        if any(k not in TERMS for k in [*conditions.include, *conditions.exclude]):
            raise ValueError("모르는 성분이에요")
        return conditions

    @field_validator("outfit")
    @classmethod
    def pinned_once(cls, conditions: OutfitConditions) -> OutfitConditions:
        if len(conditions.pinned) != len(set(conditions.pinned)):
            raise ValueError("같은 상품이 두 번 있어요")
        return conditions


class ChatOption(BaseModel):
    """조건 하나를 푸는 방법. 풀면 상품이 나오는 것만 있다."""

    group: Group
    conditions: SearchConditions  # 고르면 이대로 다시 보낸다
    total: int


class ChatOut(BaseModel):
    conditions: SearchConditions
    outfit: OutfitConditions
    cosmetics: Conditions
    pinned: list[ProductOut]  # 고정한 상품. 그 사이에 없어진 상품은 빠진다
    unused: list[str]  # 조건으로 쓰지 못한 말
    sample: bool  # 진짜 AI가 아니라 예시가 읽었다
    failed: bool  # 읽지 못해서 조건을 그대로 두었다
    limited: bool  # 오늘 말할 수 있는 횟수를 다 써서 읽지 않았다
    tool: Tool  # 무엇을 불렀는지
    products: SearchOut | None  # 코디를 불렀거나 조건이 하나도 없으면 찾지 않는다
    ranked_at: datetime | None  # 이때까지의 행동으로 상품의 순서를 정했다
    reply: str | None  # LLM이 한 말. 꺼져 있거나 보일 수 없는 말이면 null이다
    options: list[ChatOption]  # 비어 있지 않으면 무엇을 풀지 묻는 것이다
    composed: ChatOutfit | None  # 코디를 불렀을 때만 있다
    recommended: ChatCosmetics | None  # 화장품을 찾았을 때만 있다
    # 자세히 볼 상품. 상세를 불렀는데 null이면 어느 상품인지 분명하지 않은 것이다
    detail: ProductDetail | None


@router.post("/chat", responses={503: {"description": "검색 엔진이 준비되지 않음"}})
def chat(
    body: ChatIn, request: Request, session: SessionDep, user: OptionalUser
) -> ChatOut:
    tool = Tool.OUTFIT if body.pick else body.tool
    said = body.said if not body.pick else ""
    limited = bool(
        said.strip()
        and listen.model()
        and not limit.allow(
            session, user, request.client.host if request.client else ""
        )
    )
    talking = bool(said.strip() and not limited and listen.model() and talk.on())
    as_of, profile = None, None
    if user:
        as_of = session.scalars(select(func.clock_timestamp())).one()
        if body.offset and body.ranked_at:
            as_of = min(as_of, body.ranked_at)
        profile = personal.load(session, user.id, as_of, summary=talking)
        session.commit()  # LLM을 기다리는 동안 DB 연결을 붙잡지 않는다
    heard = (
        understand(
            said,
            body.conditions,
            tool,
            body.outfit.budget,
            talk.known(profile) if talking else None,
        )
        if said.strip() and not limited
        else Heard(body.conditions, tool, SAME, (), sample=False, failed=False)
    )
    products, options, composed, recommended, detail = None, [], None, None, None
    unused = list(heard.unused)
    conditions, makeup = body.outfit, body.cosmetics
    ids = {*conditions.pinned, *([body.pick] if body.pick else [])}
    if heard.outfit.pin or heard.detail:
        ids |= {*body.shown}
    known = outfit.products_of(session, ids)
    match heard.tool:  # 도구를 더하면 여기서 갈라진다
        case Tool.OUTFIT:
            conditions, unclear = outfit.change(
                conditions, heard.outfit, body.shown, known, body.pick
            )
            composed = (
                ChatOutfit(looks=[], unclear=True)
                if unclear
                else outfit.compose(session, user.id if user else None, conditions)
            )
        case Tool.PRODUCTS:
            products = _products(session, heard.conditions, body.offset, profile)
            options = (
                _looser(session, heard.conditions)
                if products and products.total == 0
                else []
            )
        case Tool.COSMETICS:
            recommended = cosmetics.find(
                session, makeup, [*heard.cosmetics], body.offset
            )
            makeup = recommended.found.conditions
            # 모르는 성분. 해석기가 말을 고쳐 적었으면 한 말을 그대로 보여 준다
            unused += [
                word if word in said else said.strip()
                for word in recommended.found.unknown
            ]
        case Tool.DETAIL if heard.detail is not None:
            one = outfit.which(heard.detail, body.shown, (), known)
            # 누가 봤는지는 상품 화면을 열 때만 남긴다. 대화는 아무것도 남기지 않는다
            detail = _detail(session, one) if one else None
    return ChatOut(
        conditions=heard.conditions,
        outfit=conditions,
        cosmetics=makeup,
        pinned=[
            ProductOut.model_validate(known[i]) for i in conditions.pinned if i in known
        ],
        unused=list(dict.fromkeys(unused)),
        sample=heard.sample,
        failed=heard.failed,
        limited=limited,
        tool=heard.tool,
        products=products,
        ranked_at=as_of if products else None,
        reply=heard.reply,
        options=options,
        composed=composed,
        recommended=recommended,
        detail=detail,
    )


def _detail(session: Session, product_id: UUID) -> ProductDetail | None:
    try:
        return get_product(product_id, session, None)
    except HTTPException:  # 그 사이에 지워졌다
        return None


def _products(
    session: Session,
    conditions: SearchConditions,
    offset: int = 0,
    profile: Profile | None = None,
) -> SearchOut | None:
    if conditions == NOTHING:
        return None
    return look(
        session,
        SearchIn(**conditions.model_dump(), offset=offset),
        partial(personal.scores, session, profile) if profile else None,
    )


def _looser(session: Session, conditions: SearchConditions) -> list[ChatOption]:
    """조건을 하나씩 풀어 실제로 찾아본다. 풀어도 없는 조건은 묻지 않는다."""
    options = []
    for group in HARD:
        nothing = {name: getattr(NOTHING, name) for name in FIELDS[group]}
        looser = conditions.model_copy(update=nothing)
        found = None if looser == conditions else _products(session, looser)
        if found and found.total:
            options.append(
                ChatOption(group=group, conditions=looser, total=found.total)
            )
    return options
