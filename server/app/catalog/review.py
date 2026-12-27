"""태깅 검토 목록. 사람이 보고 고친 값은 다시 태깅해도 바뀌지 않는다.

    python -m app.catalog.review                            기다리는 목록
    python -m app.catalog.review <상품 ID> color navy        고치기
    python -m app.catalog.review <상품 ID> materials wool cotton
    python -m app.catalog.review <상품 ID> color --empty     비우기(모르거나 해당 없음)

ponytail: 운영자 계정이 아직 없어서 API로 열지 않고 명령으로만 고친다.
"""

import argparse
from collections import defaultdict
from collections.abc import Sequence
from typing import NamedTuple
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.catalog.models import Product, ProductTag, ReviewReason, TagReview
from app.catalog.tagging import to_attribute
from app.contract import Attributes
from app.db import get_engine

LISTS = {"materials", "moods"}


class Item(NamedTuple):
    product_id: UUID
    name: str
    image_url: str | None
    attribute: str
    reason: ReviewReason
    tags: list[ProductTag]


def waiting(session: Session) -> list[Item]:
    reviews = session.execute(
        select(TagReview, Product.name, Product.image_url)
        .join(Product, Product.id == TagReview.product_id)
        .where(TagReview.resolved_at.is_(None))
        .order_by(Product.created_at, Product.id, TagReview.attribute)
    ).all()
    tags: defaultdict[tuple[UUID, str], list[ProductTag]] = defaultdict(list)
    for tag in session.scalars(
        select(ProductTag)
        .join(
            TagReview,
            (TagReview.product_id == ProductTag.product_id)
            & (TagReview.attribute == ProductTag.attribute),
        )
        .where(TagReview.resolved_at.is_(None))
        .order_by(ProductTag.source)
    ):
        tags[tag.product_id, tag.attribute].append(tag)
    return [
        Item(
            review.product_id,
            name,
            image_url,
            review.attribute,
            ReviewReason(review.reason),
            tags[review.product_id, review.attribute],
        )
        for review, name, image_url in reviews
    ]


def fix(
    session: Session, product_id: UUID, attribute: str, values: Sequence[str]
) -> None:
    """검토 목록에 있는 속성을 고친다. values가 비면 속성을 비운다.

    목록에 없으면 LookupError, 계약에 없는 값이면 ValueError다.
    """
    product = session.get(Product, product_id, with_for_update=True)
    review = session.get(TagReview, (product_id, attribute))
    if product is None or review is None:
        raise LookupError("검토 목록에 없는 속성이에요")
    if attribute not in LISTS and len(values) > 1:
        raise ValueError("값을 하나만 넣어야 하는 속성이에요")
    value = list(values) if attribute in LISTS else next(iter(values), None)
    product.attributes = Attributes.model_validate(
        product.attributes.model_dump(mode="json")
        | {attribute: to_attribute(attribute, value)}
    )
    review.value = value or None
    review.resolved_at = func.now()
    session.commit()


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.catalog.review")
    parser.add_argument("product_id", nargs="?", type=UUID)
    parser.add_argument("attribute", nargs="?")
    parser.add_argument("values", nargs="*")
    parser.add_argument("--empty", action="store_true", help="속성을 비운다")
    args = parser.parse_args(argv)
    with Session(get_engine()) as session:
        if args.product_id is None:
            items = waiting(session)
            for item in items:
                print(f"{item.product_id} {item.name} {item.image_url or '사진 없음'}")
                found = ", ".join(
                    f"{tag.source}={tag.value}({tag.confidence:.2f})"
                    for tag in item.tags
                )
                print(f"  {item.attribute} [{item.reason}] {found}")
            print(f"기다리는 것 {len(items)}개")
            return
        if not args.attribute or bool(args.values) == args.empty:
            parser.error("속성과 값을 넣거나, 비우려면 --empty를 넣어 주세요")
        try:
            fix(session, args.product_id, args.attribute, args.values)
        except ValidationError:
            parser.error("계약에 없는 값이에요(app/contract.py)")
        except (LookupError, ValueError) as error:
            parser.error(str(error))
    print("고쳤어요")


if __name__ == "__main__":
    main()
