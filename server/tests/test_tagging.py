"""상품 태깅. 배치를 돌리고, 상품은 API로, 검토는 명령으로 본다."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from test_products import product

from app.catalog import review, tagger
from app.catalog.models import Product, ProductEmbedding, ProductTag, TagRun, TagSource
from app.catalog.review import waiting
from app.catalog.tagger import Meter, Reading, Source
from app.catalog.tagging import Summary, run
from app.contract import Attributes, Category, ProductKind
from app.seed import seed

SHIRT, PANTS = UUID(int=1), UUID(int=2)
NAVY = "/api/product-images/jacket-navy-solid.png"

Reads = Callable[..., list[str]]


def add(session: Session, product_id: UUID = SHIRT, **values: Any) -> None:
    session.add(product(id=product_id, **values))
    session.commit()


def attributes(client: TestClient, product_id: UUID = SHIRT) -> dict[str, Any]:
    response = client.get(f"/api/products/{product_id}")
    assert response.status_code == 200
    found: dict[str, Any] = response.json()["attributes"]
    return found


def tags(session: Session) -> dict[tuple[str, str], tuple[Any, float, bool]]:
    session.expire_all()
    return {
        (tag.attribute, tag.source): (tag.value, tag.confidence, tag.applied)
        for tag in session.scalars(select(ProductTag))
    }


def queue(session: Session) -> list[tuple[str, str]]:
    return [(item.attribute, item.reason) for item in waiting(session)]


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> Reads:
    """모델이 할 답을 정한다. 부른 상품의 글이 돌려준 목록에 쌓인다."""

    def answer(
        image: dict[str, Any] | None = None,
        text: dict[str, Any] | None = None,
        broken: str | None = None,  # 글에 이 말이 있으면 실패한다
        cost: str = "0.002",
    ) -> list[str]:
        calls: list[str] = []

        def read(source: Source, meter: Meter) -> dict[TagSource, Reading]:
            calls.append(source.text)
            meter.cost_usd += Decimal(cost)
            if broken and broken in source.text:
                raise TimeoutError("모델이 답하지 않음")
            return {
                TagSource(name): Reading.model_validate(
                    {
                        attribute: {"value": value, "confidence": confidence}
                        for attribute, (value, confidence) in found.items()
                    }
                )
                for name, found in (("image", image), ("text", text))
                if found is not None
            }

        monkeypatch.setattr(tagger, "read", read)
        return calls

    return answer


def test_사진과_설명에서_속성이_확신도와_함께_나온다(
    client: TestClient, session: Session
) -> None:
    add(
        session,
        name="코튼 네이비 셔츠",
        description="군더더기 없이 깔끔한 셔츠예요.",
        image_url=NAVY,
    )

    assert run() == Summary(1, 0, Decimal(0))

    found = tags(session)
    assert found["color", "text"] == ("navy", 1, False)
    value, confidence, applied = found["color", "image"]
    assert (value, applied) == ("navy", True)
    assert 0.9 < confidence < 1
    assert found["materials", "text"] == (["cotton"], 1, True)
    shown = attributes(client)
    assert shown["color"]["name"] == "navy"
    assert shown["materials"] == ["cotton"]
    assert shown["moods"] == ["minimal"]
    assert shown["fit"] is None  # 모르는 것은 추측하지 않는다
    assert queue(session) == []


def test_사진과_설명이_다르면_둘_다_남고_검토_목록에_간다(
    client: TestClient, session: Session, reads: Reads
) -> None:
    reads(
        image={"color": ("gray", 0.9), "materials": (["wool"], 0.9)},
        text={"color": ("black", 0.95), "materials": (["cotton"], 0.8)},
    )
    add(session)

    run()

    assert queue(session) == [("color", "conflict"), ("materials", "conflict")]
    assert tags(session) == {
        ("color", "image"): ("gray", 0.9, True),
        ("color", "text"): ("black", 0.95, False),
        ("materials", "image"): (["wool"], 0.9, False),
        ("materials", "text"): (["cotton"], 0.8, True),
    }
    # 보이는 것은 사진을, 소재는 설명을 먼저 쓴다
    shown = attributes(client)
    assert (shown["color"]["name"], shown["materials"]) == ("gray", ["cotton"])


def test_여럿인_속성은_겹치면_다르다고_보지_않는다(
    client: TestClient, session: Session, reads: Reads
) -> None:
    reads(
        image={"moods": (["casual", "street"], 0.9)},
        text={"moods": (["casual"], 0.9)},
    )
    add(session)

    run()

    assert queue(session) == []
    assert attributes(client)["moods"] == ["casual", "street"]


def test_확신도가_낮은_값은_상품에_넣지_않고_고치면_그_값이_우선한다(
    client: TestClient, session: Session, reads: Reads
) -> None:
    reads(image={"fit": ("slim", 0.4), "color": ("navy", 0.5)})
    add(session)
    run()
    assert queue(session) == [("color", "low_confidence"), ("fit", "low_confidence")]
    assert attributes(client)["fit"] is None

    review.main([str(SHIRT), "fit", "oversized"])
    review.main([str(SHIRT), "color", "khaki"])

    assert queue(session) == []
    assert attributes(client)["fit"] == "oversized"
    assert attributes(client)["color"]["name"] == "khaki"
    # 내용이 바뀌어 다시 태깅해도 고친 값을 쓰고, 다시 묻지 않는다
    reads(image={"fit": ("slim", 0.99)}, text={"fit": ("regular", 0.99)})
    session.execute(update(Product).values(description="바뀐 설명"))
    session.commit()
    assert run().done == 1
    assert attributes(client)["fit"] == "oversized"
    assert attributes(client)["color"]["name"] == "khaki"
    assert queue(session) == []


def test_해당_없는_속성은_비우고_다시_채우지_않는다(
    client: TestClient, session: Session, reads: Reads
) -> None:
    reads(image={"pattern": ("dot", 0.9)}, text={"pattern": ("check", 0.9)})
    add(session)
    run()
    assert attributes(client)["pattern"] == "dot"

    review.main([str(SHIRT), "pattern", "--empty"])

    assert attributes(client)["pattern"] is None
    session.execute(update(Product).values(name="바뀐 이름"))
    session.commit()
    run()
    assert attributes(client)["pattern"] is None


@pytest.mark.parametrize(
    "wrong",
    [
        ["color", "charcoal"],
        ["color", "navy", "black"],
        ["color"],
        ["color", "navy", "--empty"],
        ["fit", "slim"],
    ],
    ids=["없는 값", "값이 둘", "값 없음", "값과 비우기", "목록에 없음"],
)
def test_잘못_고치면_아무것도_바뀌지_않는다(
    client: TestClient, session: Session, reads: Reads, wrong: list[str]
) -> None:
    reads(image={"color": ("gray", 0.9)}, text={"color": ("black", 0.9)})
    add(session)
    run()
    before = attributes(client)

    with pytest.raises(SystemExit):
        review.main([str(SHIRT), *wrong])

    assert attributes(client) == before
    assert queue(session) == [("color", "conflict")]


def test_검토_목록에_상품과_두_값이_나온다(
    session: Session, reads: Reads, capsys: pytest.CaptureFixture[str]
) -> None:
    reads(image={"color": ("gray", 0.9)}, text={"color": ("black", 0.95)})
    add(session, name="차콜 셔츠", image_url=NAVY)
    run()

    review.main([])

    assert capsys.readouterr().out.splitlines() == [
        f"{SHIRT} 차콜 셔츠 {NAVY}",
        "  color [conflict] image=gray(0.90), text=black(0.95)",
        "기다리는 것 1개",
    ]


def test_등록된_값은_덮지_않는다(
    client: TestClient, session: Session, reads: Reads
) -> None:
    reads(image={"fit": ("slim", 0.3), "pattern": ("solid", 0.9)})
    registered = Attributes.model_validate({"category": "top", "fit": "regular"})
    add(session, attributes=registered)

    run()

    shown = attributes(client)
    assert (shown["fit"], shown["pattern"]) == ("regular", "solid")
    assert queue(session) == []  # 이미 아는 값이라 물을 것이 없다


def test_다시_태깅해서_못_읽은_값은_비운다(
    client: TestClient, session: Session, reads: Reads
) -> None:
    reads(image={"pattern": ("solid", 0.9), "fit": ("slim", 0.9)})
    add(session)
    run()

    reads(image={"pattern": ("stripe", 0.9)})
    session.execute(update(Product).values(name="바뀐 이름"))
    session.commit()
    run()

    shown = attributes(client)
    assert (shown["pattern"], shown["fit"]) == ("stripe", None)


def test_기초_제품의_용기_색은_속성에_넣지_않는다(
    client: TestClient, session: Session, reads: Reads
) -> None:
    reads(image={"color": ("white", 0.99), "pattern": ("solid", 0.4)})
    add(session, attributes=Attributes(category=Category.SKINCARE))

    run()

    assert attributes(client)["color"] is None
    assert queue(session) == []


def test_같은_상품은_다시_부르지_않고_바뀐_상품만_부른다(
    session: Session, reads: Reads, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = reads(text={})
    add(session, SHIRT, name="셔츠")
    add(session, PANTS, name="바지", price=50_000)
    run()
    assert sorted(calls) == ["바지", "셔츠"]

    calls.clear()
    session.execute(update(Product).values(price=10_000))  # 태깅에 안 쓰는 값
    session.commit()
    assert run() == Summary(0, 0, Decimal(0))
    assert calls == []

    session.execute(update(Product).where(Product.id == PANTS).values(name="반바지"))
    session.commit()
    run()
    assert calls == ["반바지"]

    calls.clear()
    monkeypatch.setattr(tagger, "NAME", "다른 모델")
    run()
    assert sorted(calls) == ["반바지", "셔츠"]


def test_겹쳐_돌려도_한_번만_부른다(session: Session, reads: Reads) -> None:
    calls = reads(text={})
    add(session)

    with ThreadPoolExecutor() as pool:
        done = [task.result().done for task in [pool.submit(run) for _ in range(3)]]

    assert sorted(done) == [0, 0, 1]
    assert len(calls) == 1


def test_실패한_상품만_다시_돌린다(
    client: TestClient, session: Session, reads: Reads
) -> None:
    reads(text={"color": ("navy", 0.9)}, broken="바지")
    add(session, SHIRT, name="셔츠")
    add(session, PANTS, name="바지")

    assert run() == Summary(1, 1, Decimal("0.004"))

    assert attributes(client, SHIRT)["color"]["name"] == "navy"
    assert attributes(client, PANTS)["color"] is None
    errors = session.scalars(select(TagRun.error).where(TagRun.product_id == PANTS))
    assert errors.all() == ["TimeoutError: 모델이 답하지 않음"]

    calls = reads(text={"color": ("navy", 0.9)})
    assert run().done == 0  # 저절로 다시 하지 않는다
    assert run(only_failed=True).done == 1
    assert calls == ["바지"]
    assert attributes(client, PANTS)["color"]["name"] == "navy"
    assert run(only_failed=True).done == 0


@pytest.mark.parametrize(
    "values",
    [{"text": {"color": ("charcoal", 0.9)}}, {"text": {"color": ("navy", 90)}}],
    ids=["없는 색", "확신도가 1보다 큼"],
)
def test_형식에_맞지_않는_답은_실패다(
    client: TestClient, session: Session, reads: Reads, values: dict[str, Any]
) -> None:
    reads(**values)
    add(session)

    assert run().failed == 1

    assert attributes(client)["color"] is None


def test_다시_태깅하다_실패하면_전에_뽑은_값이_남는다(
    client: TestClient, session: Session, reads: Reads
) -> None:
    reads(text={"color": ("navy", 0.9)})
    add(session)
    run()

    reads(broken="바뀐")
    session.execute(update(Product).values(name="바뀐 이름"))
    session.commit()
    assert run().failed == 1

    assert attributes(client)["color"]["name"] == "navy"


def test_사진을_못_읽으면_실패로_남는다(session: Session) -> None:
    add(session, image_url="/api/product-images/없는-사진.png")

    assert run().failed == 1

    error = session.scalars(select(TagRun.error)).one()
    assert error and error.startswith("FileNotFoundError")


def test_상품마다_비용과_시간이_실패까지_남는다(session: Session, reads: Reads) -> None:
    add(session)
    reads(broken="셔츠", cost="0.003")
    run()
    reads(text={}, cost="0.002")
    run(only_failed=True)

    runs = session.scalars(select(TagRun).order_by(TagRun.id)).all()

    assert [r.cost_usd for r in runs] == [Decimal("0.003"), Decimal("0.002")]
    assert all(r.duration_ms >= 0 and r.tagger == tagger.NAME for r in runs)


def test_글과_이미지_임베딩이_저장된다(session: Session) -> None:
    add(session, SHIRT, image_url=NAVY)
    add(session, PANTS)  # 사진이 없다

    run()

    rows = session.scalars(select(ProductEmbedding)).all()
    assert {(row.product_id, row.model) for row in rows} == {
        (SHIRT, "sample-text"),
        (SHIRT, "sample-image"),
        (PANTS, "sample-text"),
    }
    assert all(any(row.vector) for row in rows)


def test_합성_상품은_태깅하지_않는다(session: Session, reads: Reads) -> None:
    calls = reads(text={})
    add(session, kind=ProductKind.SYNTHETIC)

    run()

    assert calls == []


def test_가상_입점사_상품_300개의_속성은_그대로다(session: Session) -> None:
    seed(session)
    query = select(Product.id, Product.attributes)
    before = {row.id: row.attributes for row in session.execute(query)}
    session.rollback()

    assert run() == Summary(300, 0, Decimal(0))

    assert {row.id: row.attributes for row in session.execute(query)} == before
    assert session.scalar(select(func.count()).select_from(TagRun)) == 300
