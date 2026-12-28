"""저장한 코디를 말로 고친다. 고정 후 재추천(compose.recommend) 위에 대화만 얹었다.

말에서 나온 할 일(listen.Heard)을 지금 코디에 맞춰 본다. 바꾸라고 한 칸만 비우고
나머지는 모두 `recommend`에 고정으로 넘기니, 말하지 않은 칸은 바뀔 수 없다.
고정한 칸을 바꾸라고 하거나 맞는 상품이 없으면 아무것도 바꾸지 않고, 무엇을 풀지 묻는다.

서버는 대화를 기억하지 않는다. 화면이 지금 상품과 고정과 예산을 들고 있다가 보낸다.
"""

import re
from collections.abc import Collection, Mapping, Sequence
from uuid import UUID, uuid5

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app.catalog.models import Product, ProductSize
from app.contract import Category, ProductKind
from app.outfit.compose import PART_NAMES, CannotCompose, recommend
from app.outfit.listen import KINDS, Heard, Rest, Want, color_name
from app.outfit.models import Outfit, OutfitItem, OutfitSave
from app.reco.log import Slot, Swap, record_swap

EDITED = " (고친 코디)"


class Option(BaseModel):
    """조건을 푸는 방법 하나. 고르면 이대로 다시 보낸다."""

    label: str
    wants: list[Want]
    pinned: list[UUID]
    budget: int | None


class Answer(BaseModel):
    items: list[UUID]  # 원래 코디와 같은 순서
    pinned: list[UUID]
    budget: int | None
    reply: str
    options: list[Option] = []  # 비어 있지 않으면 무엇을 풀지 묻는 것이다


def ending(word: str, closed: str, opened: str) -> str:
    """받침이 있으면 closed, 없으면 opened를 붙인다."""
    return word + (closed if (ord(word[-1]) - ord("가")) % 28 else opened)


def names(parts: Collection[Category]) -> str:
    """넓은 칸부터 부른다."""
    return ", ".join(name for part, name in PART_NAMES.items() if part in parts)


def is_kind(product: Product, want: Want) -> bool:
    def named(kind: str) -> bool:
        return re.search(kind, product.name) is not None

    return (want.kind is None or named(KINDS[want.kind].named)) and not (
        want.without and named(KINDS[want.without].named)
    )


def matches(product: Product, want: Want) -> bool:
    color = product.attributes.color
    return is_kind(product, want) and (
        want.color is None or (color is not None and color.name is want.color)
    )


def wanted_name(want: Want) -> str:
    """검은색 치마"""
    words = [color_name(want.color)] if want.color else []
    if want.without:
        words.append(f"{KINDS[want.without].label} 말고 다른")
    words.append(KINDS[want.kind].label if want.kind else PART_NAMES[want.part])
    return " ".join(words)


def looser(want: Want) -> list[tuple[str, Want]]:
    """조건을 하나씩, 그래도 없으면 모두 푼 것. 적게 푸는 것부터다."""
    part = PART_NAMES[want.part]
    found = []
    if want.color:
        found.append(
            ("색은 아무거나 괜찮아요", want.model_copy(update={"color": None}))
        )
    if want.kind or want.without:
        free = want.model_copy(update={"kind": None, "without": None})
        found.append((f"{ending(part, '이면', '면')} 다 괜찮아요", free))
        if want.color:
            found.append(
                (
                    f"{part} 종류와 색 모두 괜찮아요",
                    free.model_copy(update={"color": None}),
                )
            )
    return found


def edit(
    session: Session,
    user_id: UUID | None,
    now: Sequence[Product],
    pinned: Collection[UUID],
    budget: int | None,
    seen: Collection[UUID],
    heard: Heard,
) -> Answer:
    worn = {
        p.attributes.category: p for p in now if p.attributes.category in PART_NAMES
    }
    fixed = {part for part, p in worn.items() if p.id in pinned}

    told: list[str] = []  # 이미 반영한 고정

    def answer(reply: str = "", options: Sequence[Option] = ()) -> Answer:
        return Answer(
            items=[p.id for p in now],
            pinned=[p.id for part, p in worn.items() if part in fixed],
            budget=budget,
            reply=" ".join([*told, reply]).strip(),
            options=list(options),
        )

    if heard.unknown:
        return answer(f"알아듣지 못해서 바꾸지 않았어요: {' / '.join(heard.unknown)}")
    named = heard.keep | heard.release | heard.apart | {w.part for w in heard.swaps}
    if missing := named - worn.keys():
        return answer(
            f"이 코디에 없는 칸이라 바꾸지 않았어요: {names(missing)}."
            " 지금 있는 칸만 바꿀 수 있어요"
        )
    for want in heard.swaps:
        current = worn[want.part]
        if not want.was or is_kind(current, Want(part=want.part, kind=want.was)):
            continue
        # 지금 입은 것을 다르게 말했다. 치마를 입었는데 "청바지 대신 치마로"라고 하면
        # 이미 치마라서, 다른 치마를 달라는 말인지 알 수 없다
        if want.kind is None or matches(current, want):
            to = KINDS[want.kind or want.was].label
            other = "다른 " if want.kind else ""
            return answer(
                f"지금 {PART_NAMES[want.part]}({current.name})와 말한 것이 달라서"
                " 바꾸지 않았어요. 무엇으로 바꿀지"
                f" '{other}{ending(to, '으로', '로')} 바꿔 줘'처럼 말해 주세요"
            )

    was_fixed = set(fixed)
    wants = {want.part: want for want in heard.swaps}
    fixed = (fixed | heard.keep) - (worn.keys() if heard.release_all else heard.release)
    others = worn.keys() - wants.keys() - heard.apart
    if heard.rest is Rest.KEEP:
        fixed |= others
    elif heard.rest is Rest.SWAP:
        wants |= {part: Want(part=part) for part in others - fixed}
        if not wants:
            return answer("모두 고정해서 바꿀 칸이 없어요. 고정을 풀고 말해 주세요")
    if added := fixed - was_fixed:
        told.append(f"고정했어요: {names(added)}.")
    if freed := was_fixed - fixed:
        told.append(f"고정을 풀었어요: {names(freed)}.")
    if not wants:
        return answer("" if told else "이미 그렇게 되어 있어요.")

    def option(
        label: str,
        changed: Mapping[Category, Want] = wants,
        free: Collection[Category] = (),
        budget: int | None = budget,
    ) -> Option:
        return Option(
            label=label,
            wants=list(changed.values()),
            pinned=[p.id for part, p in worn.items() if part in fixed - set(free)],
            budget=budget,
        )

    if locked := fixed & wants.keys():
        return answer(
            f"고정한 칸이라 바꾸지 않았어요: {names(locked)}. 고정을 풀고 바꿀까요?",
            [option("고정 풀고 바꾸기", free=locked)],
        )

    on_sale = session.scalars(
        select(Product).where(
            Product.attributes["category"].astext.in_([part.value for part in wants]),
            Product.kind != ProductKind.SYNTHETIC,
            Product.price.is_not(None),
            Product.sizes.any(ProductSize.stock > 0),
            Product.id.not_in([p.id for p in now]),  # 지금 것으로 바꾸는 일은 없다
        )
    ).all()

    def fits(want: Want) -> list[UUID]:
        return [
            p.id
            for p in on_sale
            if p.attributes.category is want.part and matches(p, want)
        ]

    only: set[UUID] = set()
    for part, want in wants.items():
        found = fits(want)
        if not found:
            options = [
                option(label, {**wants, part: free})
                for label, free in looser(want)
                if fits(free)  # 풀어도 없는 조건은 묻지 않는다
            ]
            return answer(
                f"맞는 상품이 없어서 바꾸지 않았어요: {wanted_name(want)}."
                + (" 조건을 풀까요?" if options else ""),
                options,
            )
        only.update(found)

    try:
        looks = recommend(
            session,
            user_id,
            pinned=[p.id for part, p in worn.items() if part not in wants],
            budget=budget,
            parts=wants.keys(),
            seen=seen,
            only=only,
        )
    except CannotCompose as error:
        if budget is None or (error.minimum is None and error.part is None):
            # 상품은 위에서 확인했으니 한 칸에 둘이 든 것처럼 코디 자체의 문제다
            return answer(f"바꾸지 못했어요. {error.message}")
        if error.minimum is None and error.part:
            return answer(
                f"가격 정보가 없는 상품({PART_NAMES[error.part]})이 있어서 예산에 맞출"
                " 수 없어요. 예산을 풀까요?",
                [option("예산 풀기", budget=None)],
            )
        return answer(
            f"예산 {budget:,}원으로는 맞출 수 없어서 바꾸지 않았어요. 예산을 풀까요?",
            [
                option(f"{error.minimum:,}원까지 늘리기", budget=error.minimum),
                option("예산 풀기", budget=None),
            ],
        )
    chosen = {p.attributes.category: p.id for p in looks[0]}
    done = answer(f"바꿨어요: {names(wants.keys())}.")
    done.items = [
        chosen[p.attributes.category] if p.attributes.category in wants else p.id
        for p in now
    ]
    return done


def products_of(session: Session, base: Outfit, ids: Sequence[UUID]) -> list[Product]:
    """화면이 보낸 상품. 원래 코디와 칸이 하나씩 맞지 않으면 빈 목록이다."""
    found = {
        p.id: p
        for p in session.scalars(
            select(Product)
            .where(Product.id.in_(ids), Product.kind != ProductKind.SYNTHETIC)
            .options(selectinload(Product.sizes))
        )
    }
    now = [found[i] for i in ids if i in found]
    parts = [p.attributes.category for p in now]
    if len(now) < len(ids) or parts != [
        item.product.attributes.category for item in base.items
    ]:
        return []
    return now


def save(
    session: Session, user_id: UUID, base: Outfit, now: Sequence[Product], new_id: UUID
) -> bool:
    """고친 코디를 새로 저장하고, 바꾼 칸마다 행동을 남긴다. 원래 코디는 그대로 둔다.

    입어 보기처럼 고르겠다고 했을 때(저장) 한 번만 남긴다. 말하고 되돌린 것은 남기지
    않는다. 여러 칸을 바꿨으면 칸마다 하나씩이고, 남긴 칸에는 바꾸지 않은 칸만 넣는다.
    같은 번호로 다시 오면 아무것도 하지 않는다. 남이 쓴 번호면 False다.
    """
    added = session.scalar(
        insert(Outfit)
        .values(
            id=new_id,
            user_id=user_id,
            name=base.name.removesuffix(EDITED) + EDITED,
            position=0,
        )
        .on_conflict_do_nothing(index_elements=[Outfit.id])
        .returning(Outfit.id)
    )
    if added is None:
        owner = session.scalar(select(Outfit.user_id).where(Outfit.id == new_id))
        return owner == user_id
    session.add_all(
        OutfitItem(outfit_id=new_id, position=i, product_id=p.id)
        for i, p in enumerate(now)
    )
    session.add(OutfitSave(user_id=user_id, outfit_id=new_id))
    pairs = [
        (Slot(p.attributes.category), item.product_id, p.id)
        for item, p in zip(base.items, now, strict=True)
        if p.attributes.category.value in set(Slot)
    ]
    kept = {slot: str(after) for slot, before, after in pairs if before == after}
    for slot, before, after in pairs:
        if before != after:
            record_swap(
                session,
                user_id,
                Swap(
                    swap_id=uuid5(new_id, slot),
                    slot=slot,
                    before=str(before),
                    after=str(after),
                    kept=kept,
                ),
            )
    session.commit()
    return True
