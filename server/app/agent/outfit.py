"""대화에서 코디 부르기. 코디는 app/outfit/compose.py의 `recommend`가 만든다.

여기서는 말로 가리킨 상품이 화면의 어느 것인지 찾고, 맞는 코디가 없을 때 무엇을 풀면
되는지 본다. 어느 상품인지 하나로 정해지지 않으면 짐작하지 않고 묻는다.
"""

from collections.abc import Iterable, Mapping, Sequence
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.agent.change import OutfitChange, OutfitConditions, Thing
from app.catalog.models import Product
from app.contract import ProductKind
from app.outfit.compose import PARTS, CannotCompose, recommend
from app.outfit.edit import matches
from app.outfit.listen import KINDS, Want
from app.outfit.router import ComposedOut, composed


class ChatOutfit(BaseModel):
    """부른 코디. 점수는 주지 않는다."""

    looks: list[ComposedOut]
    # 어느 상품인지 분명하지 않아 묻는 것이다. 코디를 만들지 않았다
    unclear: bool = False
    reason: str = ""  # 맞는 코디가 없는 이유
    # 조건 하나를 푸는 방법. 풀면 코디가 나오는 것만 있고, 고르면 이대로 다시 보낸다
    options: list[OutfitConditions] = []


def products_of(session: Session, ids: Iterable[UUID]) -> dict[UUID, Product]:
    """화면이 보낸 ID 가운데 지금 있는 상품. 합성 상품은 화면에 나오지 않는다."""
    if not (wanted := set(ids)):
        return {}
    query = (
        select(Product)
        .where(Product.id.in_(wanted), Product.kind != ProductKind.SYNTHETIC)
        .options(selectinload(Product.sizes))
    )
    return {product.id: product for product in session.scalars(query)}


def change(
    before: OutfitConditions,
    change: OutfitChange,
    shown: Sequence[UUID],
    known: Mapping[UUID, Product],
    picked: UUID | None = None,
) -> tuple[OutfitConditions, bool]:
    """고친 조건과, 어느 상품인지 분명하지 않은지. 분명하지 않으면 고정을 더하지 않는다.

    picked는 화면에서 눌러 고른 상품이다.
    """
    pinned = [] if change.reset or {*PARTS} <= {*change.release} else [*before.pinned]
    pinned = [
        i for i in pinned if i not in known or _part(known[i]) not in change.release
    ]
    found = [_which(thing, shown, pinned, known) for thing in change.pin]
    chosen = [one for one in [*found, picked] if one]
    if unclear := None in found:
        chosen = []
    for one in chosen:
        # 한 부위에는 하나만 고정한다. 새로 고른 것이 앞의 것을 바꾼다
        pinned = [
            i
            for i in pinned
            if i != one
            and not (
                i in known and one in known and _part(known[i]) is _part(known[one])
            )
        ]
        pinned.append(one)
    if len(pinned) > len(PARTS):
        raise HTTPException(422, "고정할 수 있는 수를 넘었어요")
    budget = None if change.reset or change.unlimited else before.budget
    return OutfitConditions(
        pinned=tuple(pinned), budget=change.budget or budget
    ), unclear


def _part(product: Product) -> object:
    return product.attributes.category


def _which(
    thing: Thing,
    shown: Sequence[UUID],
    pinned: Sequence[UUID],
    known: Mapping[UUID, Product],
) -> UUID | None:
    """가리킨 상품. 하나로 정해지지 않으면 null이다.

    화면에 보이는 것부터 본다. 여럿이면 그중 이미 고정한 것이고, 화면에 없으면 앞에서
    고정한 것이다.
    """
    seen = [i for i in dict.fromkeys(shown) if i in known and _fits(known[i], thing)]
    held = [i for i in pinned if i in known and _fits(known[i], thing)]
    both = [i for i in seen if i in held] if thing != Thing() else []
    for ids in (both, seen, held):
        if ids:
            return ids[0] if len(ids) == 1 else None
    return None


def _fits(product: Product, thing: Thing) -> bool:
    part = KINDS[thing.kind].part if thing.kind else thing.part
    category = product.attributes.category
    return part in (None, category) and matches(
        product, Want(part=category, kind=thing.kind, color=thing.color)
    )


def compose(
    session: Session, user_id: UUID | None, conditions: OutfitConditions
) -> ChatOutfit:
    try:
        looks = _recommend(session, user_id, conditions)
    except CannotCompose as error:
        return ChatOutfit(
            looks=[],
            reason=error.message,
            options=_looser(session, user_id, conditions, error.minimum),
        )
    return ChatOutfit(looks=composed(session, looks, conditions.pinned))


def _recommend(
    session: Session, user_id: UUID | None, conditions: OutfitConditions
) -> list[list[Product]]:
    return recommend(
        session, user_id, pinned=conditions.pinned, budget=conditions.budget
    )


def _looser(
    session: Session,
    user_id: UUID | None,
    conditions: OutfitConditions,
    minimum: int | None,
) -> list[OutfitConditions]:
    """예산과 고정을 하나씩 풀어 실제로 만들어 본다. 풀어도 안 되는 것은 묻지 않는다."""
    # ponytail: 하나마다 상품을 다시 읽는다. 상품이 1만 개면 하나에 0.2초쯤이고 많아야
    # 여덟 번이다. 느리면 recommend가 읽은 상품을 넘겨받게 한다
    tries = [
        conditions.model_copy(
            update={"pinned": tuple(i for i in conditions.pinned if i != one)}
        )
        for one in conditions.pinned
    ]
    if conditions.budget is not None:
        tries.insert(0, conditions.model_copy(update={"budget": minimum}))
    options = []
    for looser in tries:
        try:
            _recommend(session, user_id, looser)
        except CannotCompose:
            continue
        options.append(looser)
    return options
