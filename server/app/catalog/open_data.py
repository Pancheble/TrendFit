"""고친 Open Beauty Facts 데이터를 ODbL로 공개한다(라이선스 4.4, 4.6).

우리가 정한 분류와 묶음, 자동 태깅, 성분 이름을 묶은 결과까지 모두 준다. 다른 출처의 상품은 넣지 않는다.
"""

import json
from collections.abc import Iterator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.orm import Session

from app.catalog.models import ObfItem, Product
from app.catalog.sources import OBF, SOURCES
from app.cosmetics.models import ProductIngredient
from app.db import get_engine

router = APIRouter(prefix="/open-data", tags=["catalog"])


@router.get(
    "/open-beauty-facts.jsonl",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/x-ndjson": {}}}},
)
def open_beauty_facts() -> StreamingResponse:
    return StreamingResponse(
        rows(),
        media_type="application/x-ndjson",
        headers={
            "Content-Disposition": 'attachment; filename="open-beauty-facts.jsonl"'
        },
    )


def rows() -> Iterator[str]:
    """첫 줄은 라이선스, 다음 줄부터 바코드 하나씩."""
    source = SOURCES[OBF]
    yield line(
        {
            "source": source.label,
            "source_url": source.home_url,
            "license": source.license,
            "license_url": source.license_url,
            "changes": source.changes,
        }
    )
    with Session(get_engine()) as session:
        # 전성분을 나눠 읽은 이름과, 하나로 묶은 INCI 이름. 모르는 이름이면 null이다
        read = (
            select(
                func.jsonb_agg(
                    aggregate_order_by(
                        func.jsonb_build_array(
                            ProductIngredient.raw_name, ProductIngredient.ingredient
                        ),
                        ProductIngredient.position,
                    )
                )
            )
            .where(ProductIngredient.product_id == Product.id)
            .scalar_subquery()
        )
        for item, attributes, names in session.execute(
            select(ObfItem, Product.attributes, read)
            .join(Product, Product.id == ObfItem.product_id)
            .order_by(ObfItem.source_id)
            .execution_options(yield_per=500)
        ):
            assert item.data  # 등록한 줄은 정보가 있다
            yield line(
                {
                    "code": item.source_id,
                    "url": item.source_url,
                    "fetched_on": item.fetched_on.isoformat(),
                    # 같은 상품으로 묶인 줄은 이 값이 같다
                    "group": str(item.product_id),
                    **item.data.model_dump(mode="json", exclude={"photo", "model"}),
                    "attributes": attributes.model_dump(mode="json"),
                    "read_ingredients": names or [],
                }
            )


def line(value: object) -> str:
    return json.dumps(value, ensure_ascii=False) + "\n"
