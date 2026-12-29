"""저장한 재킷에 맞춘 셔츠와 하의(#108). 홈 배치(home.py)가 옷 탭의 맨 앞에 놓는다.

기준이 되는 재킷은 둘 다 맞는 것이다.

- 지금 저장해 둔 코디에 들어 있다. 저장만 해서는 무엇이 좋았는지 알 수 없다.
- 그 재킷을 남기고 셔츠나 하의를 바꿔 봤다. 입어 보기에서 바꾼 것과 말로 고친 것을 함께
  보고, "이번만"과 어색해서 되돌린 것, 사용자가 지운 근거는 세지 않는다.

이미 산 재킷은 기준으로 쓰지 않는다. 그때는 비슷한 옷을 줄이기만 한다
(docs/algorithms/PERSONALIZATION.md의 사용자 B).

어울리는 정도는 여기서 매기지 않는다. 재킷을 고정하고 코디 조합(compose.recommend)에 묻는다.
"""

from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import Any, Final, NamedTuple
from uuid import UUID

from sqlalchemy import select, type_coerce
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.contract import Category, ProductKind
from app.outfit.compose import CannotCompose, recommend
from app.outfit.models import OutfitItem, OutfitSave
from app.reco.log import Slot
from app.reco.models import Action, ActionKind
from app.reco.preference import forgotten_at

KIND: Final = "jacket"  # 근거의 종류. 행동 하나가 아니라서 ActionKind에 넣지 않는다
PARTS = (Category.TOP, Category.BOTTOM)
# 아래 둘은 재지 않고 정한 시작값이다
JACKETS = 3  # 최근에 저장하거나 바꿔 본 것부터 이만큼만 기준으로 쓴다
LOOKS = 3  # 재킷이 여럿이어도 모두 합쳐 셔츠와 하의 세 벌이다


class Jacket(NamedTuple):
    id: UUID
    at: datetime  # 저장했거나 남기고 바꿔 본 마지막 때

    @property
    def key(self) -> str:
        """근거를 지우는 키."""
        return f"{KIND}:{self.id}"

    def reason(self) -> dict[str, Any]:
        return {
            "source": self.key,
            "kind": KIND,
            "after": str(self.id),
            "before": None,
            "attributes": [],
        }


def jackets(
    session: Session,
    users: Collection[UUID],
    bought: Mapping[UUID, Collection[UUID]],
) -> dict[UUID, list[Jacket]]:
    """사람마다 다음 배치가 기준으로 쓸 재킷. 최근 것부터 JACKETS개까지다."""
    forgotten = forgotten_at(session, users)
    found = {}
    for user_id, mine in candidates(session, users, forgotten).items():
        left = [
            jacket
            for jacket in mine
            if jacket.id not in bought.get(user_id, ())
            and (
                (gone := forgotten.get((user_id, jacket.key))) is None
                or jacket.at > gone
            )
        ]
        if left:
            found[user_id] = left[:JACKETS]
    return found


def candidates(
    session: Session,
    users: Collection[UUID],
    forgotten: Mapping[tuple[UUID, str], datetime],
) -> dict[UUID, list[Jacket]]:
    """저장해 두었고 남기고 바꿔 본 재킷 모두. 산 것과 기준에서 지운 것도 있다."""
    saved: dict[tuple[UUID, UUID], datetime] = {}
    for user_id, product_id, at in session.execute(
        select(OutfitSave.user_id, OutfitItem.product_id, OutfitSave.created_at)
        .join(OutfitItem, OutfitItem.outfit_id == OutfitSave.outfit_id)
        .join(Product, Product.id == OutfitItem.product_id)
        .where(
            OutfitSave.user_id.in_(users),
            Product.kind != ProductKind.SYNTHETIC,
            type_coerce(Product.attributes, JSONB)["category"].astext == Category.OUTER,
        )
    ):
        saved[user_id, product_id] = max(at, saved.get((user_id, product_id), at))
    if not saved:
        return {}

    swaps: list[tuple[UUID, dict[str, Any], datetime]] = []
    not_taste: set[tuple[UUID, str]] = set()
    for user_id, kind, detail, at in session.execute(
        select(Action.user_id, Action.kind, Action.detail, Action.created_at).where(
            Action.user_id.in_({user_id for user_id, _ in saved}),
            Action.kind.in_(
                (ActionKind.SWAP, ActionKind.ONLY_THIS_TIME, ActionKind.AWKWARD_REVERT)
            ),
        )
    ):
        if kind == ActionKind.SWAP:
            swaps.append((user_id, detail, at))
        else:
            not_taste.add((user_id, detail["swap_id"]))

    kept: dict[tuple[UUID, UUID], datetime] = {}
    for user_id, detail, at in swaps:
        outer = detail["kept"].get(Slot.OUTER)
        if outer is None or detail["slot"] not in PARTS:
            continue
        pair = (user_id, UUID(outer))
        gone = forgotten.get((user_id, f"swap:{detail['swap_id']}"))
        if (
            pair in saved
            and (user_id, detail["swap_id"]) not in not_taste
            and (gone is None or at > gone)
        ):
            kept[pair] = max(at, kept.get(pair, at))

    found: dict[UUID, list[Jacket]] = {}
    for (user_id, product_id), at in kept.items():
        last = max(at, saved[user_id, product_id])
        found.setdefault(user_id, []).append(Jacket(product_id, last))
    for mine in found.values():
        mine.sort(key=lambda jacket: (jacket.at, jacket.id), reverse=True)
    return found


def match(
    session: Session,
    user_id: UUID,
    mine: Sequence[Jacket],
    options: Mapping[UUID, Category],
) -> dict[UUID, Jacket]:
    """추천할 상품과 그것을 맞춘 재킷을 놓을 순서대로. 재킷마다 한 벌씩 번갈아 놓는다.

    options는 추천해도 되는 상품이다. 셔츠나 하의가 하나도 없으면 있는 쪽만 고른다.
    """
    left = {i: part for i, part in options.items() if part in PARTS}
    looks: dict[int, tuple[Jacket, list[UUID]]] = {}  # 자리 → 한 벌
    for first, jacket in enumerate(mine):
        if not left:
            break
        try:
            found = recommend(
                session,
                user_id,
                pinned=[jacket.id],
                parts=set(left.values()),
                only=left.keys(),
            )
        except CannotCompose:  # 배치가 도는 동안 상품이 지워지거나 품절됐다
            continue
        places = range(first, LOOKS, len(mine))
        for place, look in zip(places, found, strict=False):
            chosen = [product.id for product in look if product.id != jacket.id]
            looks[place] = jacket, chosen
            for product_id in chosen:
                left.pop(product_id, None)
    return {
        product_id: jacket
        for _, (jacket, chosen) in sorted(looks.items())
        for product_id in chosen
    }
