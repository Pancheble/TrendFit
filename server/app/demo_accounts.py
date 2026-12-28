"""시연용 A·B 상태를 만든다. 다시 돌리면 처음 상태로 돌아간다.

    python -m app.demo_accounts          # 만들기. 비밀번호를 받는다
    python -m app.demo_accounts reset    # 비밀번호는 두고 처음 상태로 되돌리기

A·B 계정의 것만 지우고 다시 쌓는다. 다른 회원, 상품, 주문은 건드리지 않는다.
시연용 치수와 가상 얼굴을 준비하고, 홈의 추천은 평소와 같은 배치가 만든다.

비밀번호는 환경 변수 DEMO_A_PASSWORD, DEMO_B_PASSWORD로 받고, 없으면 물어본다.
"""

import os
import sys
from getpass import getpass
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from pydantic import ValidationError
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.db import get_engine
from app.order.models import Order, OrderLine, OrderStatus, Payment, PaymentStatus
from app.order.payment import give_back
from app.outfit.models import OutfitSave
from app.outfit.seed import OUTFITS
from app.reco import home, preference, ranking
from app.reco.log import Slot, Swap, record, record_swap
from app.reco.models import ActionKind
from app.seed import seed
from app.shop.auth import hasher
from app.shop.consent import CONSENTS
from app.shop.models import (
    BodyMeasurements,
    Consent,
    ConsentKind,
    LoginAttempt,
    User,
    WishlistItem,
)
from app.shop.router import Signup
from app.tryon.models import Person

EMAILS = {"A": "demo-a@trendfit.example", "B": "demo-b@trendfit.example"}

# 두 사람이 똑같이 저장하는 코디와 그 안의 상품(outfit/seed.py)
LOOK = "가죽 재킷 코디"
JACKET, KNIT, SKIRT, TINT = OUTFITS[LOOK]

# A는 재킷이 좋았다. 재킷은 남기고 하의만 바꿔 본다
A_BOTTOMS = ("데님 블랙 청바지", "데님 네이비 청바지")
A_WISHES = ("데님 블랙 청바지 2",)
# B는 립 색이 좋았다. 립을 세 번 바꾸고 연한 색에서 멈춘다
B_LIPS = ("27호 레드 벨벳 틴트", "03호 오렌지 글로우 틴트", "35호 핑크 벨벳 틴트")
B_WISHES = ("32호 핑크 매트 립스틱",)


def create(session: Session, passwords: dict[str, str]) -> None:
    hashes = {}
    for name, email in EMAILS.items():
        try:
            Signup(email=email, password=passwords[name])
        except ValidationError:
            raise SystemExit(f"{name} 계정의 비밀번호는 8~128자여야 해요") from None
        hashes[name] = hasher.hash(passwords[name])
    restore(session, hashes)


def reset(session: Session) -> None:
    found = {
        email: password_hash
        for email, password_hash in session.execute(
            select(User.email, User.password_hash).where(
                User.email.in_(EMAILS.values())
            )
        )
    }
    if len(found) < len(EMAILS):
        raise SystemExit("A·B 계정이 아직 없어요. reset 없이 돌려 먼저 만들어 주세요")
    restore(session, {name: found[email] for name, email in EMAILS.items()})


def wipe(session: Session) -> None:
    """A·B가 남긴 것을 모두 지운다. 주문이 잡은 재고는 돌려놓는다."""
    users = select(User.id).where(User.email.in_(EMAILS.values()))
    # 정리 배치(order.sweep)와 같은 재고를 두 번 돌려놓지 않게 잠근다
    held = session.scalars(
        select(Payment.id)
        .where(Payment.user_id.in_(users), Payment.status != PaymentStatus.FAILED)
        .with_for_update()
    ).all()
    give_back(
        session,
        session.scalars(
            select(OrderLine)
            .outerjoin(Order, Order.id == OrderLine.order_id)
            .where(
                OrderLine.payment_id.in_(held),
                # 취소한 주문의 재고는 취소할 때 이미 돌아왔다
                or_(Order.id.is_(None), Order.status != OrderStatus.CANCELED),
            )
        ),
    )
    session.execute(delete(LoginAttempt).where(LoginAttempt.email.in_(EMAILS.values())))
    # 회원의 것은 모두 users를 지우면 함께 지워진다(외래 키의 CASCADE)
    session.execute(delete(User).where(User.email.in_(EMAILS.values())))


def behave(session: Session, a: UUID, b: UUID) -> None:
    """화면에서 한 것과 같은 모양으로 남긴다. 추천 결과는 넣지 않는다."""
    ids = dict(session.execute(select(Product.name, Product.id)).all())
    outfit_id = uuid5(NAMESPACE_URL, f"trendfit:virtual:outfit:{LOOK}")
    jacket = ids[JACKET]

    def view(user: UUID, *names: str) -> None:
        for name in names:
            record(session, user, ActionKind.VIEW, ids[name])

    def wish(user: UUID, *names: str) -> None:
        for name in names:
            session.add(WishlistItem(user_id=user, product_id=ids[name]))
            record(session, user, ActionKind.WISH, ids[name])

    def swaps(user: UUID, slot: Slot, start: str, names: tuple[str, ...]) -> None:
        worn = {Slot.OUTER: JACKET, Slot.TOP: KNIT, Slot.BOTTOM: SKIRT, Slot.LIP: TINT}
        worn[slot] = start
        for name in names:
            record_swap(
                session,
                user,
                Swap(
                    # 다시 만들어도 근거의 순서가 같게 늘 같은 번호를 쓴다
                    swap_id=uuid5(NAMESPACE_URL, f"trendfit:demo:{user}:{name}"),
                    slot=slot,
                    before=str(ids[worn[slot]]),
                    after=str(ids[name]),
                    kept={
                        s: str(jacket if s is Slot.OUTER else ids[n])
                        for s, n in worn.items()
                        if s is not slot
                    },
                ),
            )
            worn[slot] = name

    for user in (a, b):
        session.add(OutfitSave(user_id=user, outfit_id=outfit_id))
        view(user, *OUTFITS[LOOK])
    view(a, *A_BOTTOMS)
    wish(a, *A_WISHES)
    swaps(a, Slot.BOTTOM, SKIRT, A_BOTTOMS)
    view(b, *B_LIPS)
    wish(b, *B_WISHES)
    swaps(b, Slot.LIP, TINT, B_LIPS)


def restore(session: Session, hashes: dict[str, str]) -> None:
    # 새 DB에서도 이 명령만으로 되게 상품과 코디를 넣는다. 있으면 그대로 둔다
    seed(session)
    wipe(session)
    users = {name: uuid4() for name in EMAILS}
    session.add_all(
        User(
            id=users[name],
            email=email,
            password_hash=hashes[name],
            tryon_person=Person.FACE_ROUND,
        )
        for name, email in EMAILS.items()
    )
    session.flush()
    # 시연용 가상 치수에만 현재 신체 정보 동의 문구를 기록한다
    version, text = CONSENTS[ConsentKind.BODY]
    for user_id in users.values():
        session.add(
            Consent(user_id=user_id, kind=ConsentKind.BODY, version=version, text=text)
        )
        session.add(
            BodyMeasurements(user_id=user_id, height_cm=170, weight_kg=60, shoe_mm=250)
        )
    behave(session, users["A"], users["B"])
    session.commit()
    ranking.rebuild(session)
    preference.rebuild(session)
    home.rebuild(session)


if __name__ == "__main__":
    if sys.argv[1:] == ["reset"]:
        with Session(get_engine()) as session:
            reset(session)
        print("처음 상태로 되돌렸어요: " + ", ".join(EMAILS.values()))
    elif sys.argv[1:]:
        raise SystemExit("사용법: python -m app.demo_accounts [reset]")
    else:
        passwords = {
            name: os.environ.get(f"DEMO_{name}_PASSWORD")
            or getpass(f"{name} 계정({email}) 비밀번호: ")
            for name, email in EMAILS.items()
        }
        with Session(get_engine()) as session:
            create(session, passwords)
        print("만들었어요: " + ", ".join(EMAILS.values()))
