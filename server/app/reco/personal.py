"""서비스의 행동 기록과 상품 속성으로 개인 스타일 프로필을 만든다(#187).

actions 표 → Event, 상품의 Attributes → Item으로 바꾸고 계산은 profile.py가 한다. 상품
데이터가 바뀌면 이 파일만 고친다. 지금은 대화로 찾기(app/agent)만 쓰고, 홈은 전처럼
preference.py와 home.py의 식으로 돈다.

- 값의 이름은 서비스의 것(Attributes) 그대로다. 점수 규칙은 style_traits.py의 RULES다.
- 취소, "이번만", 어색해서 되돌림은 profile.py가 뺀다. 사용자가 지운 근거(Forgotten)와
  바꿀 때 품절이던 상품은 여기서 넘겨준다.
- 홈처럼 입어 보기에 칸이 있는 상품의 행동만 읽는다. 모자 같은 나머지는 스타일 프로필
  화면에 근거가 나오지 않아서, 배워도 사용자가 지울 수 없다.
- 입술 색은 옷 색과 다른 특성(lip_color)으로 둔다. 빨간 립을 샀다고 빨간 옷을 올리지 않는다.
"""

from collections.abc import Collection, Mapping
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.models import Product, visible
from app.contract import Attributes, Category
from app.reco.models import Action, ActionKind
from app.reco.preference import SLOTS, features, forgotten_at
from app.reco.profile import (
    Common,
    Event,
    Item,
    Profile,
    Summary,
    build,
    common,
    score,
    summarize,
)
from app.reco.style_traits import RULES

LIP_COLOR = "lip_color"


def to_item(product_id: UUID, attributes: Attributes) -> Item:
    found = dict(features(attributes))
    if attributes.category is Category.LIP and "color" in found:
        found[LIP_COLOR] = found.pop("color")
    return Item(
        str(product_id),
        str(attributes.category),
        # 지금 속성에는 신뢰도가 없다. 적혀 있으면 믿는다
        {trait: dict.fromkeys(values, 1.0) for trait, values in found.items()},
    )


def to_event(action: Action) -> Event | None:
    """상품이 아닌 것(헤어)을 바꾼 것은 build가 상품을 못 찾아 건너뛴다."""
    detail = action.detail
    user = str(action.user_id)
    kind = ActionKind(action.kind)  # DB에서는 글자로 온다
    if kind is ActionKind.SWAP:
        return Event(
            user,
            detail["after"],
            kind,
            action.created_at,
            ref=detail["swap_id"],
            instead_of=detail["before"],
            sold_out=detail.get("before_sold_out", False),
        )
    if kind in (ActionKind.ONLY_THIS_TIME, ActionKind.AWKWARD_REVERT):
        return Event(user, "", kind, action.created_at, ref=detail["swap_id"])
    if action.product_id is None:
        return None
    return Event(
        user,
        str(action.product_id),
        kind,
        action.created_at,
        detail.get("from"),
        # 장바구니는 사이즈마다, 구매는 주문의 줄마다 따로 취소된다
        f"{detail.get('order_id')}:{detail.get('size')}",
    )


def load(
    session: Session, user_id: UUID, as_of: datetime, *, summary: bool = False
) -> Profile | None:
    """as_of까지의 행동으로 만든 프로필. 쓸 기록이 없으면 null이다.

    지운 근거는 as_of 뒤에 지웠어도 쓰지 않는다. summary면 요약에 필요한 흔한 정도까지
    센다. 상품 전체를 읽어야 해서 순서만 정할 때는 하지 않는다.
    """
    # ponytail: 한 사람의 행동을 매번 모두 읽는다. 느려지면 반감기의 몇 배보다 오래된
    # 것을 자른다
    events = [
        event
        for action in session.scalars(
            select(Action)
            .where(Action.user_id == user_id, Action.created_at <= as_of)
            .order_by(Action.id)
        )
        if (event := to_event(action))
    ]
    if not events:
        return None
    touched = {event.product for event in events} | {
        event.instead_of for event in events if event.instead_of
    }
    items = {
        key: item
        for key, item in items_of(session, _ids(touched)).items()
        if item.group in SLOTS
    }
    profile = build(
        str(user_id),
        events,
        items,
        RULES,
        as_of,
        forgotten={
            source: at for (_, source), at in forgotten_at(session, [user_id]).items()
        },
        usual=_usual(session) if summary else {},
    )
    return profile if profile.learned else None


def _ids(values: Collection[str]) -> list[UUID]:
    found = []
    for value in values:
        try:
            found.append(UUID(value))
        except ValueError:  # 헤어 스타일의 이름
            continue
    return found


def items_of(session: Session, ids: Collection[UUID]) -> dict[str, Item]:
    return {
        str(product_id): to_item(product_id, attributes)
        for product_id, attributes in session.execute(
            select(Product.id, Product.attributes).where(Product.id.in_(ids), visible())
        )
    }


def _usual(session: Session) -> Common:
    # ponytail: 상품 전체를 말할 때마다 읽는다. 상품 10,200개에 0.2초다. 답하기를 늘 켜
    # 두게 되면 몇 분 동안 기억해 둔다
    return common(
        to_item(product_id, attributes)
        for product_id, attributes in session.execute(
            select(Product.id, Product.attributes).where(visible())
        )
    )


def scores(
    session: Session, profile: Profile, ids: Collection[UUID]
) -> Mapping[UUID, float]:
    """상품마다의 취향 점수. 같은 분류의 상품끼리만 견준다."""
    return {
        UUID(key): score(item, profile, RULES)
        for key, item in items_of(session, ids).items()
    }


def summary_of(profile: Profile) -> tuple[Summary, int]:
    """요약과, 그 바탕이 된 행동의 수."""
    sources = {source for taste in profile.learned.values() for source in taste.sources}
    return summarize(profile, RULES), len(sources)
