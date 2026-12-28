"""개인화 홈과 기억한 취향. 홈은 배치(home.py)가 만들어 둔 것을 읽기만 한다."""

from collections.abc import Iterable
from datetime import UTC, datetime
from itertools import groupby
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import ColumnElement, delete, func, select, type_coerce, update
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.orm import Session, joinedload, selectinload

from app.catalog.models import Product
from app.catalog.router import ORDER, ProductOut, Sort
from app.contract import ProductKind
from app.db import SessionDep
from app.reco.home import TABS, Tab, excluded, owned
from app.reco.jacket import KIND as JACKET
from app.reco.jacket import candidates, jackets
from app.reco.log import Slot
from app.reco.models import (
    ActionKind,
    Forgotten,
    Home,
    HomeItem,
    Ranking,
    RankingRun,
)
from app.reco.preference import Source, evidence
from app.shop.auth import CurrentUser, OptionalUser
from app.shop.router import errors

router = APIRouter(tags=["reco"])

POPULAR = 7  # 데스크톱 한 줄
SHOWN = 14  # 탭마다 데스크톱 두 줄

EvidenceKind = Literal[
    ActionKind.VIEW,
    ActionKind.WISH,
    ActionKind.CART_ADD,
    ActionKind.PURCHASE,
    ActionKind.SWAP,
    "jacket",  # 저장한 재킷에 맞췄다(jacket.py). 행동 하나가 아니다
]
# preference.features의 속성과 헤어의 style
Attribute = Literal["color", "fit", "pattern", "length", "material", "mood", "style"]


class EvidenceOut(BaseModel):
    """근거 문장의 재료. 문장은 화면이 만든다(web/src/evidence.ts)."""

    source: str  # 지우거나 되돌릴 때 쓰는 키
    kind: EvidenceKind
    slot: Slot
    after: str  # 고른 상품의 이름. 헤어 칸이면 헤어 스타일
    before: str | None  # 칸 바꾸기에서 버린 것


class Reason(EvidenceOut):
    attributes: list[Attribute]  # 추천한 상품이 근거와 같은 속성


class Pick(BaseModel):
    product: ProductOut
    reasons: list[Reason]  # LLM이나 점수가 고른 순서. 없으면 인기 덕분에 나왔다


class HomeTab(BaseModel):
    tab: Tab
    items: list[Pick]
    personal: bool  # 내 기록으로 만들었는지. 아니면 인기순이다
    computed_at: datetime | None  # 이 순서를 만든 때. 인기순이면 랭킹을 만든 때다


class Popular(BaseModel):
    """모두에게 같은 구역. 랭킹 화면의 앞쪽과 같다."""

    items: list[ProductOut]
    ranked_at: datetime | None  # 랭킹을 마지막으로 만든 때. 한 번도 없으면 null


class HomeOut(BaseModel):
    popular: Popular
    tabs: list[HomeTab]


def by_rank(
    session: Session, limit: int, *filters: ColumnElement[bool]
) -> list[ProductOut]:
    """상품 목록의 인기순과 같은 순서.

    점수가 없는 상품은 뒤에 오고, 그중 살 수 없는 상품이 맨 뒤다.
    """
    products = session.scalars(
        select(Product)
        .outerjoin(Ranking, Ranking.product_id == Product.id)
        .where(Product.kind != ProductKind.SYNTHETIC, *filters)
        .options(selectinload(Product.sizes))
        .order_by(
            *ORDER[Sort.POPULAR],
            Product.price.is_(None),
            Product.created_at.desc(),
            Product.id,
        )
        .limit(limit)
    )
    return [ProductOut.model_validate(p) for p in products]


def names_of(session: Session, ids: Iterable[str]) -> dict[str, str]:
    """상품 ID → 이름. 지워진 상품은 없다."""
    found = session.execute(
        select(Product.id, Product.name).where(Product.id.in_(map(UUID, ids)))
    )
    return {str(product_id): name for product_id, name in found}


def picks(session: Session, user_id: UUID) -> dict[str, list[Pick]]:
    """배치가 만들어 둔 추천을 탭마다 묶는다.

    맞춘 재킷이 배치 뒤에 지워졌으면 그 추천도 뺀다. 남겨 두면 까닭 없이 맨 앞에 있다.
    """
    rows = session.scalars(
        select(HomeItem)
        .where(HomeItem.user_id == user_id)
        .options(joinedload(HomeItem.product).selectinload(Product.sizes))
        .order_by(HomeItem.tab, HomeItem.position)
    ).all()
    reasons = [reason for row in rows for reason in row.reasons]
    names = names_of(
        session, {r[k] for r in reasons for k in ("after", "before") if r[k]}
    )
    rows = [
        row
        for row in rows
        if all(r["kind"] != JACKET or r["after"] in names for r in row.reasons)
    ]
    return {
        tab: [
            Pick(
                product=ProductOut.model_validate(row.product),
                reasons=[
                    Reason.model_validate(
                        reason
                        | {
                            "slot": Slot.OUTER
                            if reason["kind"] == JACKET
                            else row.product.attributes.category,
                            "after": names[reason["after"]],
                            "before": names.get(reason["before"]),
                        }
                    )
                    for reason in row.reasons
                    # 배치 뒤에 지워진 상품은 이름을 말할 수 없다
                    if {reason["after"], reason["before"]} - {None} <= names.keys()
                ],
            )
            for row in found
        ][:SHOWN]
        for tab, found in groupby(rows, key=lambda row: row.tab)
    }


@router.get("/home")
def get_home(session: SessionDep, user: OptionalUser) -> HomeOut:
    """품절된 상품도 랭킹처럼 그대로 보인다. 지워진 상품은 저절로 빠진다.

    만들어 둔 추천이 없는 탭은 인기순으로 채운다. 이때도 산 것과 찜한 것은 뺀다.
    """
    run = session.get(RankingRun, 1)
    ranked_at = run.computed_at if run else None
    home = session.get(Home, user.id) if user else None
    if home and not home.personal:
        home = None
    mine = picks(session, home.user_id) if home else {}
    skip = excluded(session, [user.id])[user.id] if user else set()
    category = type_coerce(Product.attributes, JSONB)["category"].astext
    return HomeOut(
        popular=Popular(
            items=by_rank(session, POPULAR, Product.id.in_(select(Ranking.product_id))),
            ranked_at=ranked_at,
        ),
        tabs=[
            HomeTab(
                tab=tab,
                items=mine.get(tab)
                or [
                    Pick(product=product, reasons=[])
                    for product in by_rank(
                        session,
                        SHOWN,
                        category.in_(categories),
                        Product.id.not_in(skip),
                    )
                ],
                personal=home is not None,
                computed_at=home.computed_at if home else ranked_at,
            )
            for tab, categories in TABS.items()
        ],
    )


class Taste(BaseModel):
    """취향 하나. 색이 남색, 소재가 울."""

    attribute: Attribute
    value: str  # navy, wool, ...


class Remembered(EvidenceOut):
    at: datetime  # 그 행동을 한 때
    chosen: list[Taste]
    dropped: list[Taste]  # 칸 바꾸기에서 버린 쪽
    # 재킷(jacket)은 취향이 아니라 맞출 기준이라 둘 다 비어 있다


class Owned(BaseModel):
    source: str
    product: ProductOut


class Memory(BaseModel):
    """둘 다 최근 것부터. 지운 것은 없다."""

    remembered: list[Remembered]
    owned: list[Owned]


def owned_products(session: Session, user_id: UUID) -> list[Owned]:
    bought = owned(session, [user_id]).get(user_id, {})
    products = session.scalars(
        select(Product)
        .where(Product.id.in_(bought))
        .options(selectinload(Product.sizes))
    )
    return [
        Owned(source=f"owned:{p.id}", product=ProductOut.model_validate(p))
        for p in sorted(products, key=lambda p: (bought[p.id], p.id), reverse=True)
    ]


def remembered(session: Session, user_id: UUID) -> list[Remembered]:
    """다음 배치가 쓸 근거. 배치와 같은 함수로 읽어서 쓰는 것과 보이는 것이 같다."""
    found: dict[Source, tuple[str, list[Taste], list[Taste]]] = {}
    today = datetime.now(UTC).date()
    for _, slot, attribute, item in evidence(session, today, users=[user_id]):
        _, chosen, dropped = found.setdefault(item.source, (slot, [], []))
        for tastes, values in (chosen, item.chosen), (dropped, item.dropped):
            tastes += [
                Taste.model_validate({"attribute": attribute, "value": value})
                for value in sorted(values)
            ]
    bases = jackets(session, [user_id], owned(session, [user_id])).get(user_id, [])
    names = names_of(
        session,
        {str(jacket.id) for jacket in bases}
        | {
            value
            for source, (slot, *_) in found.items()
            if slot != Slot.HAIR
            for value in (source.after, source.before)
            if value
        },
    )
    tastes_of = [
        Remembered.model_validate(
            {
                "source": source.key,
                "kind": source.kind,
                "slot": slot,
                # 헤어는 상품이 아니라서 스타일 그대로 둔다
                "after": names.get(source.after, source.after),
                "before": source.before and names.get(source.before, source.before),
                "at": source.at,
                "chosen": chosen,
                "dropped": dropped,
            }
        )
        for source, (slot, chosen, dropped) in found.items()
    ]
    fitting = [
        Remembered(
            source=jacket.key,
            kind=JACKET,
            slot=Slot.OUTER,
            after=names[str(jacket.id)],
            before=None,
            at=jacket.at,
            chosen=[],
            dropped=[],
        )
        for jacket in bases
        if str(jacket.id) in names  # 그사이 지워졌다
    ]
    return sorted(
        [*tastes_of, *fitting], key=lambda item: (item.at, item.source), reverse=True
    )


@router.get("/me/memory", responses=errors(401))
def get_memory(user: CurrentUser, session: SessionDep) -> Memory:
    return Memory(
        remembered=remembered(session, user.id),
        owned=owned_products(session, user.id),
    )


def check_source(session: Session, user_id: UUID, source: str) -> None:
    """이미 지운 것도 있는 것으로 본다. 남의 것은 없는 것과 똑같이 답한다."""
    today = datetime.now(UTC).date()
    found = evidence(session, today, users=[user_id], with_forgotten=True)
    if any(item.source.key == source for *_, item in found):
        return
    saved = candidates(session, [user_id], forgotten={}).get(user_id, [])
    if any(jacket.key == source for jacket in saved):
        return
    bought = owned(session, [user_id], with_forgotten=True).get(user_id, {})
    if source not in {f"owned:{product_id}" for product_id in bought}:
        raise HTTPException(404, "없는 기록이에요")


def remake_home(session: Session, user_id: UUID) -> None:
    """다음 배치가 새 행동이 없어도 홈을 다시 만들게 한다."""
    session.execute(update(Home).where(Home.user_id == user_id).values(stale=True))


# 근거 지우기와 되돌리기. 행동 원본은 고치지 않는다
@router.delete("/me/memory/{source}", status_code=204, responses=errors(401, 404))
def forget(source: str, user: CurrentUser, session: SessionDep) -> None:
    check_source(session, user.id, source)
    session.execute(
        insert(Forgotten)
        .values(user_id=user.id, source=source)
        # 지운 뒤에 다시 한 행동까지 지운다
        .on_conflict_do_update(
            index_elements=["user_id", "source"], set_={"forgotten_at": func.now()}
        )
    )
    remake_home(session, user.id)
    session.commit()


@router.put("/me/memory/{source}", status_code=204, responses=errors(401, 404))
def restore(source: str, user: CurrentUser, session: SessionDep) -> None:
    check_source(session, user.id, source)
    session.execute(
        delete(Forgotten).where(
            Forgotten.user_id == user.id, Forgotten.source == source
        )
    )
    remake_home(session, user.id)
    session.commit()
