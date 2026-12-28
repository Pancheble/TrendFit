"""이미지를 만드는 곳. 진짜 편집 모델(#51)은 `edit` 하나만 바꿔 끼운다.

지금은 외부 API를 부르지 않고, 상품 그림을 마네킹 모양으로 늘어놓은 예시를 그린다.
"""

from base64 import b64encode
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.catalog.models import Product
from app.catalog.photos import file_of
from app.catalog.virtual import RGB
from app.contract import ProductKind
from app.reco.log import Slot
from app.tryon.models import Clothing, HairStyle, Person, Photo
from app.tryon.storage import fresh, unseal

FACES = Path(__file__).parent / "faces"


@dataclass
class Model:
    """옷을 입혀 볼 사람. 내 사진이거나 가상 얼굴 그림이다."""

    image: bytes
    media_type: str


@dataclass
class Look:
    products: dict[Slot, Product]
    hair: HairStyle | None
    clothes: dict[Slot, Clothing] = field(default_factory=dict)  # 렌즈로 넣은 내 옷
    photos: dict[Slot, bytes] = field(default_factory=dict)  # 내 옷의 JPEG
    model: Model | None = None


@dataclass
class Edited:
    image: bytes
    media_type: str
    sample: bool


def load_model(
    session: Session, photo_id: UUID | None, face: Person | None
) -> Model | None:
    """원본이 그새 지워졌으면 NoResultFound. 사진 없이 그리지 않는다."""
    if photo_id:
        data = session.scalars(select(Photo.data).where(Photo.id == photo_id)).one()
        return Model(unseal(data), "image/jpeg")
    if face:
        return Model((FACES / f"{face}.svg").read_bytes(), "image/svg+xml")
    return None


def load_photos(look: Look) -> dict[Slot, bytes]:
    return {slot: unseal(mine.data) for slot, mine in look.clothes.items()}


def load_look(session: Session, slots: dict[str, str]) -> Look:
    """칸에 든 것을 읽는다. 지워진 상품과 내 옷은 빈 칸이 된다."""
    ids = {Slot(s): UUID(v) for s, v in slots.items() if s != Slot.HAIR}
    products = {
        p.id: p
        for p in session.scalars(
            select(Product)
            .where(Product.id.in_(ids.values()), Product.kind != ProductKind.SYNTHETIC)
            .options(selectinload(Product.sizes))
        )
    }
    clothes = {
        c.id: c
        for c in session.scalars(
            select(Clothing).where(Clothing.id.in_(ids.values()), fresh(Clothing))
        )
    }
    hair = slots.get(Slot.HAIR)
    return Look(
        products={s: products[i] for s, i in ids.items() if i in products},
        hair=HairStyle(hair) if hair else None,
        clothes={s: clothes[i] for s, i in ids.items() if i in clothes},
    )


HAIR = {
    HairStyle.LONG_STRAIGHT: "M188 92a52 52 0 0 1 104 0v128h-104z",
    HairStyle.LONG_WAVE: "M188 92a52 52 0 0 1 104 0q18 22 0 44q18 22 0 44q14 20 0 40"
    "h-104q-14-20 0-40q-18-22 0-44q-18-22 0-44z",
    HairStyle.MEDIUM: "M188 92a52 52 0 0 1 104 0v84h-104z",
    HairStyle.BOB: "M184 92a56 56 0 0 1 112 0v46h-112z",
}
# 칸마다 그림을 놓는 자리 (x, y, 너비). 그림은 4:5다
PLACES = {
    Slot.OUTER: (20, 170, 220),
    Slot.TOP: (240, 170, 220),
    Slot.DRESS: (240, 170, 220),
    Slot.BOTTOM: (140, 385, 200),
    Slot.SHOES: (350, 500, 110),
    Slot.BAG: (20, 500, 110),
}


def edit(look: Look) -> Edited:
    parts = []
    if look.hair:
        parts.append(f'<path d="{HAIR[look.hair]}" fill="#4a3a34"/>')
    parts.append('<ellipse cx="240" cy="104" rx="36" ry="44" fill="#d9d5ce"/>')
    if lip := look.products.get(Slot.LIP):
        color = lip.attributes.color
        r, g, b = RGB[color.name] if color else (180, 120, 120)
        parts.append(
            f'<ellipse cx="240" cy="126" rx="13" ry="6" fill="rgb({r},{g},{b})"/>'
        )
    for slot, (x, y, width) in PLACES.items():
        product = look.products.get(slot)
        image, media_type = look.photos.get(slot), "image/jpeg"
        if (
            product
            and product.image_url
            and not product.image_url.startswith("https://")
        ):
            file = file_of(product.image_url)
            if file.is_file():
                image = file.read_bytes()
                media_type = "image/png" if file.suffix == ".png" else "image/jpeg"
        if image:
            data = b64encode(image).decode()
            parts.append(
                f'<image x="{x}" y="{y}" width="{width}" height="{width * 5 // 4}" '
                f'href="data:{media_type};base64,{data}"/>'
            )
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 480 640">'
        '<rect width="480" height="640" fill="#f4f2ee"/>'
        f"{''.join(parts)}</svg>"
    )
    return Edited(svg.encode(), "image/svg+xml", sample=True)
