"""입어 보기. 이미지는 작업으로 넣기만 하고 worker.py가 만든다."""

from collections.abc import Callable
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session, undefer

from app.catalog.models import Product
from app.catalog.router import ProductOut
from app.contract import ProductKind
from app.db import SessionDep
from app.order.router import AddLook, Cart, put_look_in_cart
from app.outfit.router import OutfitProduct
from app.outfit.router import find as find_outfit
from app.reco.log import Slot, Swap, mark_swap, record_swap
from app.reco.models import ActionKind
from app.shop.auth import CurrentUser
from app.shop.models import User
from app.shop.router import errors
from app.tryon.clothes import ClothingOut, find_clothing
from app.tryon.editor import Look, load_look
from app.tryon.models import Choice, HairStyle, JobStatus, Person, Tryon, TryonJob
from app.tryon.person import chosen, private
from app.tryon.storage import unseal

router = APIRouter(prefix="/tryons", tags=["tryon"])

# MVP에서 바꾸는 칸
Swappable = Literal[Slot.BOTTOM, Slot.HAIR, Slot.LIP]
SWAPPABLE = (Slot.BOTTOM, Slot.HAIR, Slot.LIP)

# 취향으로 배우지 않게 표시를 함께 남기는 선택
NOT_TASTE: dict[
    Choice, Literal[ActionKind.ONLY_THIS_TIME, ActionKind.AWKWARD_REVERT]
] = {
    Choice.ONLY_THIS_TIME: ActionKind.ONLY_THIS_TIME,
    Choice.AWKWARD: ActionKind.AWKWARD_REVERT,
}


class Start(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outfit_id: UUID


class SwapIn(BaseModel):
    """바꿀 칸 하나만 받는다. 나머지 칸은 서버가 가진 것을 쓴다."""

    model_config = ConfigDict(extra="forbid")

    job_id: UUID  # 화면이 만든다. 같은 요청이 다시 와도 작업은 하나다
    slot: Swappable
    value: str  # 상품 ID나 헤어 스타일
    # 그 칸을 본 뒤 고르기까지. 화면이 보이는 동안만 잰다. 5분을 넘으면 자리를 비운
    # 것으로 보고 보내지 않는다(web/src/TryOn.tsx)
    elapsed_ms: int | None = Field(None, ge=0, le=300_000)


class Wear(BaseModel):
    """내 옷 하나를 종류에 맞는 칸에 넣는다."""

    model_config = ConfigDict(extra="forbid")

    job_id: UUID  # SwapIn의 것과 같다
    clothing_id: UUID


class Locks(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slots: set[Slot]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    choice: Choice


class PersonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    person: Person


class Image(BaseModel):
    url: str
    sample: bool  # 진짜 편집이 아닌 예시 그림


class Wearing(BaseModel):
    """칸 하나. 헤어는 hair에, 상품은 product에, 내 옷은 mine에 든다.

    셋 다 null이면 비었다.
    """

    slot: Slot
    product: ProductOut | None
    hair: HairStyle | None
    mine: ClothingOut | None  # 파는 상품이 아니라서 담기와 합계에서 빠진다


class SlotOut(Wearing):
    product: OutfitProduct | None  # 담을 때 사이즈를 고른다
    locked: bool


class Candidate(Wearing):
    """바꾼 뒤. 골라야 지금 모습이 된다."""

    job_id: UUID
    status: JobStatus
    image: Image | None


class TryonOut(BaseModel):
    id: UUID
    outfit_id: UUID | None
    slots: list[SlotOut]  # 든 칸과, 비었어도 바꿀 수 있는 칸
    image: Image | None  # 지금 모습
    image_pending: bool  # 처음 여는 이미지를 만드는 중
    candidate: Candidate | None
    total: int  # 지금 칸에 든 모든 상품
    available_total: int  # 품절을 뺀 합. 한 번에 담으면 이만큼 담긴다


def owned(session: Session, user: User, tryon_id: UUID, *, lock: bool = False) -> Tryon:
    """남의 것은 없는 것과 똑같이 답한다. 바꾸는 요청은 잠가서 차례로 처리한다."""
    query = select(Tryon).where(Tryon.id == tryon_id, Tryon.user_id == user.id)
    tryon = session.scalar(query.with_for_update() if lock else query)
    if tryon is None:
        raise HTTPException(404, "없는 입어 보기예요")
    return tryon


def enqueue(session: Session, user: User, job: TryonJob) -> None:
    """지금 고른 모습으로 작업을 큐에 넣는다. SQS로 옮기면 commit 뒤에 번호를 보낸다."""
    person, photo = chosen(session, user)
    job.photo_id = photo.id if photo else None
    job.face = None if person == Person.PHOTO else person
    session.add(job)


def image_of(job: TryonJob | None) -> Image | None:
    if job is None or job.status != JobStatus.DONE:
        return None
    return Image(
        url=f"/api/tryons/{job.tryon_id}/images/{job.id}", sample=bool(job.sample)
    )


def wearing(look: Look, slot: Slot) -> Wearing:
    product = look.products.get(slot)
    mine = look.clothes.get(slot)
    return Wearing(
        slot=slot,
        product=ProductOut.model_validate(product) if product else None,
        hair=look.hair if slot == Slot.HAIR else None,
        mine=ClothingOut.of(mine) if mine else None,
    )


def out(session: Session, tryon: Tryon) -> TryonOut:
    look = load_look(session, tryon.slots)
    candidate = None
    # 사진을 지우면 그 사진으로 만든 작업도 없어진다
    job = tryon.candidate_job_id and session.get(TryonJob, tryon.candidate_job_id)
    if job:
        assert job.slot is not None
        candidate = Candidate(
            **wearing(load_look(session, job.slots), Slot(job.slot)).model_dump(),
            job_id=job.id,
            status=job.status,
            image=image_of(job),
        )
    image = tryon.image_job_id and session.get(TryonJob, tryon.image_job_id)
    pending = not image and session.scalar(
        select(TryonJob.id).where(
            TryonJob.tryon_id == tryon.id,
            TryonJob.slot.is_(None),
            TryonJob.status.in_((JobStatus.QUEUED, JobStatus.RUNNING)),
        )
    )
    products = look.products.values()
    slots = []
    for slot in Slot:
        if slot in tryon.slots or slot in SWAPPABLE:
            product = look.products.get(slot)
            worn = wearing(look, slot)
            slots.append(
                SlotOut(
                    slot=slot,
                    product=product and OutfitProduct.model_validate(product),
                    hair=worn.hair,
                    mine=worn.mine,
                    locked=slot in tryon.locked,
                )
            )
    return TryonOut(
        id=tryon.id,
        outfit_id=tryon.outfit_id,
        slots=slots,
        total=sum(p.price or 0 for p in products),
        available_total=sum(p.price or 0 for p in products if p.buyable),
        image=image_of(image or None),
        image_pending=bool(pending),
        candidate=candidate,
    )


def drop_candidate(session: Session, tryon: Tryon) -> None:
    """바꾼 뒤를 버린다. 아직 시작하지 않은 작업은 만들지 않는다."""
    session.execute(
        update(TryonJob)
        .where(
            TryonJob.id == tryon.candidate_job_id, TryonJob.status == JobStatus.QUEUED
        )
        .values(status=JobStatus.CANCELED)
    )
    tryon.candidate_job_id = None


@router.post("", status_code=201, responses=errors(401, 404))
def start_tryon(body: Start, user: CurrentUser, session: SessionDep) -> TryonOut:
    """코디의 옷을 칸마다 넣는다. 스킨케어처럼 칸이 없는 상품은 뺀다."""
    outfit = find_outfit(session, body.outfit_id, user)
    products = [item.product for item in outfit.items]
    slots = {
        p.attributes.category.value: str(p.id)
        for p in products
        if p.attributes.category.value in set(Slot)
    }
    tryon = Tryon(user_id=user.id, outfit_id=body.outfit_id, slots=slots)
    session.add(tryon)
    session.flush()
    enqueue(session, user, TryonJob(tryon_id=tryon.id, slots=slots))
    session.commit()
    return out(session, tryon)


@router.get("/{tryon_id}", responses=errors(401, 404))
def get_tryon(tryon_id: UUID, user: CurrentUser, session: SessionDep) -> TryonOut:
    return out(session, owned(session, user, tryon_id))


@router.post("/{tryon_id}/cart", responses=errors(401, 404, 409))
def add_tryon_to_cart(
    tryon_id: UUID, body: AddLook, user: CurrentUser, session: SessionDep
) -> Cart:
    """지금 모습의 상품을 담는다. 고르기 전인 바꾼 뒤는 담지 않는다."""
    # 잠가서 담는 동안 칸이 바뀌지 않게 한다
    tryon = owned(session, user, tryon_id, lock=True)
    products = list(load_look(session, tryon.slots).products.values())
    # 화면이 본 상품이 칸에 없으면 다른 탭에서 바꿨거나 지워진 것이다.
    # 새로 든 상품은 보낸 사이즈가 없어 아래에서 걸린다
    if body.sizes.keys() - {p.id for p in products}:
        raise HTTPException(409, "그 사이에 칸이 바뀌었어요. 다시 확인해 주세요")
    return put_look_in_cart(session, user.id, products, body)


@router.put("/{tryon_id}/locks", responses=errors(401, 404))
def set_locks(
    tryon_id: UUID, body: Locks, user: CurrentUser, session: SessionDep
) -> TryonOut:
    """고정할 칸 전체를 받는다. 바꿔 보던 칸을 고정하면 바꾼 뒤를 버린다."""
    tryon = owned(session, user, tryon_id, lock=True)
    tryon.locked = sorted(body.slots)
    if tryon.candidate_job_id:
        job = session.get(TryonJob, tryon.candidate_job_id)
        if job and job.slot in tryon.locked:
            drop_candidate(session, tryon)
    session.commit()
    return out(session, tryon)


@router.post("/{tryon_id}/swaps", status_code=202, responses=errors(401, 404, 409))
def swap(
    tryon_id: UUID, body: SwapIn, user: CurrentUser, session: SessionDep
) -> TryonOut:
    """지금 모습에서 칸 하나를 바꾼 이미지를 부탁하고 바로 답한다.

    작업 번호는 candidate.job_id다. 앞서 부탁한 것은 새것으로 바뀐다.
    """
    tryon = owned(session, user, tryon_id, lock=True)
    return request_swap(
        session,
        user,
        tryon,
        body.job_id,
        body.slot,
        body.value,
        lambda: fits(session, body.slot, body.value),
        body.elapsed_ms,
    )


@router.post("/{tryon_id}/clothes", status_code=202, responses=errors(401, 404, 409))
def wear(
    tryon_id: UUID, body: Wear, user: CurrentUser, session: SessionDep
) -> TryonOut:
    """렌즈로 넣은 내 옷을 종류에 맞는 칸에 넣어 본다. 그 뒤는 칸 바꾸기와 같다."""
    # 잠가 두면 그 사이에 옷을 지워도 이 작업까지 함께 지워진다(storage.delete_clothes)
    mine = find_clothing(session, user, body.clothing_id, lock=True)
    tryon = owned(session, user, tryon_id, lock=True)
    return request_swap(
        session, user, tryon, body.job_id, Slot(mine.slot), str(mine.id), lambda: True
    )


def request_swap(
    session: Session,
    user: User,
    tryon: Tryon,
    job_id: UUID,
    slot: Slot,
    value: str,
    allowed: Callable[[], bool],
    elapsed_ms: int | None = None,
) -> TryonOut:
    before = session.get(TryonJob, job_id)
    if before:
        same = before.tryon_id == tryon.id and before.slot == slot
        if not same or before.slots.get(slot) != value:
            raise HTTPException(409, "이미 쓴 작업 번호예요")
        return out(session, tryon)
    if slot in tryon.locked:
        raise HTTPException(409, "고정한 칸은 바꿀 수 없어요")
    if not allowed():
        raise HTTPException(404, "이 칸에 넣을 수 없어요")
    if tryon.slots.get(slot) == value:
        raise HTTPException(409, "지금 고른 것과 같아요")
    failed = tryon.candidate_job_id and session.get(TryonJob, tryon.candidate_job_id)
    # 만들지 못한 것을 다시 부탁하면 처음 고를 때 잰 시간을 잇는다
    if (
        elapsed_ms is None
        and failed
        and failed.status == JobStatus.FAILED
        and failed.slot == slot
        and failed.slots.get(slot) == value
    ):
        elapsed_ms = failed.elapsed_ms
    drop_candidate(session, tryon)
    enqueue(
        session,
        user,
        TryonJob(
            id=job_id,
            tryon_id=tryon.id,
            slot=slot,
            slots={**tryon.slots, slot: value},
            elapsed_ms=elapsed_ms,
        ),
    )
    tryon.candidate_job_id = job_id
    session.commit()
    return out(session, tryon)


@router.put("/{tryon_id}/person", responses=errors(401, 404, 409))
def set_person(
    tryon_id: UUID, body: PersonIn, user: CurrentUser, session: SessionDep
) -> TryonOut:
    """내 사진이나 가상 얼굴을 고르고 지금 모습을 다시 만든다. 칸은 그대로다."""
    tryon = owned(session, user, tryon_id, lock=True)
    user.tryon_person = body.person
    if chosen(session, user)[0] is None:
        raise HTTPException(409, "사진을 먼저 올려 주세요")
    # 예전 모습으로 만들던 것은 늦게 끝나도 버린다
    session.execute(
        update(TryonJob)
        .where(
            TryonJob.tryon_id == tryon.id,
            TryonJob.status.in_((JobStatus.QUEUED, JobStatus.RUNNING)),
        )
        .values(status=JobStatus.CANCELED)
    )
    tryon.candidate_job_id = None
    tryon.image_job_id = None
    enqueue(session, user, TryonJob(tryon_id=tryon.id, slots=tryon.slots))
    session.commit()
    return out(session, tryon)


def fits(session: Session, slot: Slot, value: str) -> bool:
    if slot == Slot.HAIR:
        return value in set(HairStyle)
    try:
        product = session.get(Product, UUID(value))
    except ValueError:
        return False
    return (
        product is not None
        # 다른 표기(대문자 등)로 온 같은 ID가 기록에 따로 남지 않게 한다
        and str(product.id) == value
        and product.kind != ProductKind.SYNTHETIC
        and product.attributes.category.value == slot
        and product.image_url is not None  # 사진이 없으면 입혀 볼 수 없다
    )


@router.post("/{tryon_id}/swaps/{job_id}/decision", responses=errors(401, 404, 409))
def decide(
    tryon_id: UUID,
    job_id: UUID,
    body: Decision,
    user: CurrentUser,
    session: SessionDep,
) -> TryonOut:
    """바꾼 결과를 보고 고른다. 행동은 이때 한 번 남는다.

    고르지 않고 지나친 것은 좋아서 바꾼 것인지 알 수 없어 남기지 않는다.
    """
    tryon = owned(session, user, tryon_id, lock=True)
    job = session.get(TryonJob, job_id)
    if job and job.tryon_id == tryon.id and job.choice == body.choice:
        return out(session, tryon)  # 같은 요청이 다시 왔다
    if job is None or tryon.candidate_job_id != job_id:
        raise HTTPException(409, "그 사이에 다른 것으로 바뀌었어요")
    if job.status != JobStatus.DONE:
        raise HTTPException(409, "이미지가 아직 없어요")
    assert job.slot is not None

    slot = Slot(job.slot)
    with session.begin_nested() as recording:
        record_swap(
            session,
            user.id,
            Swap(
                swap_id=job.id,
                slot=slot,
                before=tryon.slots.get(slot),
                after=job.slots[slot],
                kept={Slot(s): v for s, v in tryon.slots.items() if s != slot},
                elapsed_ms=job.elapsed_ms,
            ),
        )
        mark = NOT_TASTE.get(body.choice)
        # 표시 없이 바꾼 것만 남으면 취향으로 잘못 배운다. 차라리 둘 다 남기지 않는다
        if mark and not mark_swap(session, user.id, job.id, mark):
            recording.rollback()
    if body.choice != Choice.AWKWARD:  # 어색하면 전 모습 그대로 둔다
        tryon.slots = job.slots
        tryon.image_job_id = job.id
    job.choice = body.choice
    tryon.candidate_job_id = None
    session.commit()
    return out(session, tryon)


@router.get(
    "/{tryon_id}/images/{job_id}", response_class=Response, responses=errors(401, 404)
)
def get_image(
    tryon_id: UUID,
    job_id: UUID,
    user: CurrentUser,
    session: SessionDep,
) -> Response:
    job = session.scalar(
        select(TryonJob)
        .join(Tryon, Tryon.id == TryonJob.tryon_id)
        .where(TryonJob.id == job_id, Tryon.id == tryon_id, Tryon.user_id == user.id)
        .options(undefer(TryonJob.image))
    )
    if job is None or job.image is None:
        raise HTTPException(404, "없는 이미지예요")
    data = unseal(job.image) if job.sealed else job.image
    return private(data, job.media_type)
