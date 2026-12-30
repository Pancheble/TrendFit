"""화장품 성분 추천: 성분 이름을 묶고, 조건을 전성분 표로만 확인하고, 이어 말한 조건을 든다."""

import re
from itertools import combinations
from time import perf_counter
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from test_measurements import agree, member
from test_preference import attributes
from test_products import product

from app.contract import ProductKind, SkinType
from app.cosmetics import store
from app.cosmetics.conditions import Change, Conditions, Op, apply
from app.cosmetics.count import report
from app.cosmetics.dictionary import GROUPS
from app.cosmetics.listen import understand
from app.cosmetics.models import IngredientList, ProductIngredient
from app.cosmetics.names import (
    INGREDIENTS,
    TERMS,
    find_term,
    match,
    read,
    search,
)
from app.cosmetics.papers import STUDIES, Outcome
from app.cosmetics.parse import split
from app.cosmetics.research import find
from app.cosmetics.skin import RULES
from app.cosmetics.sources import SAMPLE
from app.cosmetics.words import (
    OTHER_PRODUCT,
    OUTCOMES,
    SKIN_NAMES,
    absent,
    forbidden,
    no_research,
    other_ingredient,
    present,
)

URL = "/api/cosmetics/recommendations"


@pytest.mark.parametrize(
    "names",
    [
        ("정제수", "Water", "AQUA", "Aqua/Water/Eau", "Water (Aqua)"),
        ("나이아신아마이드", "Niacinamide", "NIACINAMIDE (5%)", "나이아신아마이드 5%"),
        ("향료", "Parfum", "Fragrance", "Parfum (Fragrance)", "FRAGRANCE/PARFUM"),
        ("소듐하이알루로네이트", "Sodium Hyaluronate", "sodium  hyaluronate*"),
        ("세라마이드엔피", "Ceramide NP", "Ceramide 3"),
        ("1,2-헥산다이올", "1,2-Hexanediol"),
        ("티타늄디옥사이드", "Titanium Dioxide", "CI 77891", "ci77891"),
    ],
)
def test_같은_성분의_다른_이름이_하나로_묶인다(names: tuple[str, ...]) -> None:
    found = {match(name) for name in names}
    assert len(found) == 1
    assert None not in found


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Sodium Hyaluronate", "Hyaluronic Acid"),
        ("Alcohol", "Cetearyl Alcohol"),  # 에탄올과 지방 알코올
        ("Tocopherol", "Tocopheryl Acetate"),
        ("Ceramide NP", "Ceramide AP"),
        ("Sodium Laureth Sulfate", "Sodium Lauryl Sulfate"),
        ("Disodium EDTA", "Tetrasodium EDTA"),
        ("CI 42090", "CI 42053"),
    ],
)
def test_이름이_비슷해도_다른_성분은_묶지_않는다(one: str, other: str) -> None:
    assert match(one)
    assert match(other)
    assert match(one) != match(other)


@pytest.mark.parametrize(
    "name",
    [
        "Water/Unknown Ferment",
        "Water/Glycerin",  # 서로 다른 성분이라 어느 쪽인지 알 수 없다
        "Ceramide 2",  # NS와 NG로 갈라진 옛 이름이다
        "PEG-31 Glyceryl Stearate",  # "31 G"를 함량으로 지우면 PEG-30과 섞인다
        "CI 12345 (Blue 1)",  # 번호와 색 이름이 서로 다르다
        "CI 15850 / Unknown Ferment",
        "CI 12345 (CI 54321)",
        "Vitamin E",  # 토코페롤인지 토코페릴아세테이트인지 알 수 없다
        "fragrance from natural essential oils",
        "глицерин",
        "살리실산비슷한것",
        "바셀린",  # 사람이 부르는 말이라 전성분에서는 받지 않는다
        "글리세린비슷한것",
        "",
        # 조각이거나 섞은 원료라 무엇이 들었는지 알 수 없는 이름
        "Extract",
        "Vitamin C",
        "Palmitate",
        "Sodium EDTA",
        "Emulsifying Wax",
        "Macadamia Oil",  # 두 종의 기름을 함께 부른다
        "Wine",  # 에탄올이 들어 있다
    ],
)
def test_확실하지_않은_이름은_추측하지_않는다(name: str) -> None:
    assert match(name) is None


def test_사전에서_한_이름은_한_성분만_가리킨다() -> None:
    # 겹치면 names.py를 불러올 때 멈춘다. 여기서는 모든 이름이 제 성분으로 돌아오는지 본다
    for item in INGREDIENTS.values():
        for name in (item.inci, item.korean, *item.aliases):
            assert match(name) == item.inci, name
            term = find_term(name)
            assert term, name
            assert item.inci in term.ingredients
    shown_names = [term.name for term in TERMS.values()]
    assert len(shown_names) == len(set(shown_names))  # 같은 이름이 둘이면 고를 수 없다
    for name, (_, _, members) in GROUPS.items():
        assert len(members) > 1, name
        assert set(members) <= INGREDIENTS.keys(), name
    used = {key for rule in RULES.values() for key in (*rule.first, *rule.last)}
    assert used <= TERMS.keys()


def test_전성분_글을_성분으로_나눈다() -> None:
    raw = (
        "전성분: 정제수, 글리세린(식물성, 유기농), 1,2-헥산다이올,\n향료. "
        "[+/- CI 77891, 마이카]"
    )
    assert split(raw) == [
        ("정제수", False),
        ("글리세린(식물성, 유기농)", False),
        ("1,2-헥산다이올", False),
        ("향료", False),
        ("CI 77891", True),
        ("마이카", True),
    ]
    assert split("  전성분:  ") == []
    # 닫히지 않은 괄호 뒤의 성분을 잃어버리지 않는다
    assert [name for name, _ in split("Aqua, Parfum (Linalool, Glycerin")][-1] == (
        "Glycerin"
    )


@pytest.mark.parametrize(
    ("raw", "found"),
    [
        ("Parfum (Limonene, Linalool)", ["Parfum", "Limonene", "Linalool"]),
        ("Citrus Peel Oil (Limonene)", [None, "Limonene"]),
        ("Glycerin (vegetable)", ["Glycerin"]),
        ("Tocopherol (Vitamin E)", ["Tocopherol"]),
        ("Water (Aqua/Eau)", ["Water"]),
        ("Butyrospermum Parkii (Shea) Butter", ["Butyrospermum Parkii (Shea) Butter"]),
        (
            "Phenoxyethanol (and) Ethylhexylglycerin",
            ["Phenoxyethanol", "Ethylhexylglycerin"],
        ),
        ("CI 77491/77492/77499", ["CI 77491", "CI 77492", "CI 77499"]),
        ("Parfum (Limonene and Linalool)", ["Parfum", "Limonene", "Linalool"]),
        ("Parfum (Limonene & Linalool)", ["Parfum", "Limonene", "Linalool"]),
        ("향료(리모넨과 리날룰)", ["Parfum", "Limonene", "Linalool"]),
        # 아는 성분만 묶고, 나머지는 모르는 이름으로 남겨 없다고 말하지 않게 한다
        ("Parfum (Limonene and 처음 보는 향)", ["Parfum", "Limonene", None]),
        ("Parfum (contains Limonene)", ["Parfum", None]),
        # 설명이나 한 성분의 이름은 나누지 않는다
        ("Glycerin (vegetable and natural)", ["Glycerin"]),
        ("Glycerin (from plants and minerals)", ["Glycerin"]),
    ],
)
def test_괄호_안이나_붙여_적은_성분을_놓치지_않는다(
    raw: str, found: list[str | None]
) -> None:
    assert [row.ingredient for row in read(raw)] == found


@pytest.mark.parametrize(
    ("raw", "names"),
    [
        ("INGREDIENTS AQUA, Glycerin", ["Water", "Glycerin"]),
        ("Inactive ingredients: Water, Mica", ["Water", "Mica"]),
        ("Aqua [Water, Eau], Mica", ["Water", "Mica"]),
        (
            "Water, Mica [+/- CI 77891, CI 15850]",
            ["Water", "Mica", "Titanium Dioxide", "CI 15850"],
        ),
        (
            "Water, Butylphenyl\nMethylpropional",
            ["Water", "Butylphenyl Methylpropional"],
        ),
        ("Water\nGlycerin\nMica", ["Water", "Glycerin", "Mica"]),
        (
            "Water, Titanium Dioxide [nano], /, ---, 0.1g, Mica",
            ["Water", "Titanium Dioxide", "Mica"],
        ),
        ("Limonene*, Mica, *from natural essential oils", ["Limonene", "Mica"]),
        (
            "Water, FD&amp;C Yellow No. 5 Lake, Red 33 (Cl 17200)",
            ["Water", "CI 19140", "CI 17200"],
        ),
        ("Water, вода", ["Water", None]),
        # 덧붙인 말 속에 성분이 있으면 버리지 않는다. 버리면 향료가 없는 것처럼 보인다
        ("Water, fragrance from natural essential oils", ["Water", None]),
        ("Water, (Linalool, Citral)", ["Water", "Linalool", "Citral"]),
        ("Silica (dimethicone coated)", ["Silica", None]),
        ("CI 42090 (Blue 2)", ["CI 42090", "CI 73015"]),
        # 산화철은 셋을 함께 부르는 이름이라 번호와 어긋나지 않는다
        ("Mica, CI 77499 / Iron Oxides", ["Mica", "CI 77499"]),
        ("1, 2-Hexanediol, Mica", ["1,2-Hexanediol", "Mica"]),
        ("Aqua - Glycerin - Parfum", ["Water", "Glycerin", "Parfum"]),
        ("Water. Glycerin. Fra - grance", ["Water", "Glycerin", "Parfum"]),
        ("Water, Glycerin Seed OlL", ["Water", None]),
        ("Helianthus Annuus Seed OlL", ["Helianthus Annuus Seed Oil"]),
        ("Water, Organic Glycerin", ["Water", "Glycerin"]),
        ("1165932 B - INGREDIENTS: Aqua / Water, Mica", ["Water", "Mica"]),
        ("Mica, C142090, C1 17200", ["Mica", "CI 42090", "CI 17200"]),
        ("Mica, Limonene/Ingredients: Aqua", ["Mica", "Limonene", "Water"]),
        ("Mica, Parfum / Fragrance (F.I.L. C159447/2).", ["Mica", "Parfum"]),
        ("Mica, Linalool. *Biologique", ["Mica", "Linalool"]),
        ("Mica, Octocrylene 8% w/w, Parfum²", ["Mica", "Octocrylene", "Parfum"]),
        # 이름만 이어 적은 글은 모두 아는 이름일 때만 나눈다
        ("Limonene Linalool", ["Limonene", "Linalool"]),
        ("Limonene Unknown Linalool", [None]),
        # Lanolin Alcohol과 Lanolin, Alcohol 가운데 어느 쪽인지 알 수 없다
        ("Lanolin Alcohol Water", [None]),
    ],
)
def test_실제_포장의_표기를_읽는다(raw: str, names: list[str | None]) -> None:
    """Open Beauty Facts의 전성분에서 잘못 읽던 모양이다."""
    assert [row.ingredient for row in read(raw)] == names


@pytest.mark.parametrize(
    "name",
    ["PEG-8 Beeswax", "Arginine PCA", "PPG-12 Dimethicone", "Shea Butter Cetyl Esters"],
)
def test_두_성분의_이름으로_된_한_성분을_나누지_않는다(name: str) -> None:
    """나누면 들어 있지 않은 성분이 들었다고 말하게 된다."""
    assert [row.ingredient for row in read(f"Water, {name}")] == ["Water", name]


def test_모르는_PEG_성분을_아는_두_성분으로_나누지_않는다() -> None:
    assert [row.ingredient for row in read("PEG-8 Lanolin")] == [None]


@pytest.mark.parametrize(
    "raw",
    [
        "Limonene " * 5000,
        "a. " * 5000,
        "Limonene - " * 3000 + "x",
        "CI 12345 " + "green" * 5000 + "x",
        "CI 12345 " + "red " * 5000 + "x",
        "1," * 5000,
        "Water" + " " * 5000 + "x",
        "Parfum (" * 2000 + ")" * 2000,
    ],
    ids=[
        "이름 반복",
        "마침표",
        "줄표",
        "색 이름 반복",
        "색 낱말 반복",
        "숫자",
        "빈칸",
        "겹친 괄호",
    ],
)
def test_까다로운_글에도_멈추지_않는다(raw: str) -> None:
    """이름을 찾는 식이 되돌아가기를 거듭하면 글 하나로 서버가 멈춘다."""
    started = perf_counter()
    read(raw)
    assert perf_counter() - started < 2


@pytest.mark.parametrize(
    ("group", "inside", "outside"),
    [
        ("parabens", ["Isobutylparaben", "Sodium Methylparaben"], ["Phenoxyethanol"]),
        (
            "sulfates",
            ["Ammonium Lauryl Sulfate", "Sodium Coco-Sulfate", "Sodium Oleth Sulfate"],
            [
                "Sodium Sulfate",
                "Magnesium Sulfate",
                "Behentrimonium Methosulfate",
                "PEG-5 Cocomonium Methosulfate",
            ],
        ),
        (
            "silicones",
            [
                "Amodimethicone",
                "Cyclohexasiloxane",
                "Phenyl Trimethicone",
                "Dimethiconol",
                "Stearoxytrimethylsilane",
            ],
            ["Silica", "Silica Dimethyl Silylate"],
        ),
        (
            "alcohols",
            ["SD Alcohol 40-B", "Isopropyl Alcohol"],
            ["Cetyl Alcohol", "Benzyl Alcohol", "Phenethyl Alcohol", "Lanolin Alcohol"],
        ),
        (
            "fragrances",
            [
                "Lavandula Angustifolia (Lavender) Oil",
                "Aroma",
                "Linalyl Acetate",
                "Menthol",
            ],
            ["Olea Europaea Fruit Oil", "Mineral Oil"],
        ),
        # 기름과 증류수는 향을 내는 식물이면 넣고, 볶거나 짠 기름은 넣지 않는다
        (
            "fragrances",
            [
                "Pine Oil",
                "L-Limonene",
                "Lilial",
                "Mandarin Oil",
                "Lavandula Angustifolia Flower Water",
                "Citrus Limon Fruit Oil",
            ],
            ["Rosa Canina Seed Oil", "Carica Papaya Seed Oil"],
        ),
        (
            "ceramides",
            ["Hydroxypalmitoyl Sphinganine"],
            ["Phytosphingosine", "Glycosphingolipids"],
        ),
        ("cica", ["Centella Asiatica Leaf Water"], ["Centaurea Cyanus Flower Extract"]),
        (
            "retinoids",
            ["Retinyl Acetate", "Sodium Retinoyl Hyaluronate"],
            ["Resorcinol"],
        ),
        ("vitamin_c", ["Sodium Ascorbyl Phosphate"], ["Sorbic Acid"]),
        ("aha", ["Malic Acid"], ["Citric Acid", "Sodium Lactate"]),
        ("iron_oxides", ["CI 77489"], ["CI 77891"]),
    ],
)
def test_아는_이름이_늘어도_묶음에서_빠지지_않는다(
    group: str, inside: list[str], outside: list[str]
) -> None:
    """빠지면 파라벤을 뺐는데 Isobutylparaben이 든 상품이 나온다."""
    members = TERMS[group].ingredients
    assert {match(name) for name in inside} <= set(members)
    assert not {match(name) for name in outside} & set(members)
    assert None not in {match(name) for name in outside}


def test_히알루론산을_말하면_같은_이름으로_부르는_성분을_함께_찾는다() -> None:
    term = find_term("히알루론산")
    assert term
    assert {"Hyaluronic Acid", "Sodium Hyaluronate"} <= set(term.ingredients)
    exact = find_term("Sodium Hyaluronate")
    assert exact
    assert exact.ingredients == ("Sodium Hyaluronate",)
    assert find_term("없는성분") is None
    jelly = find_term("바셀린")
    assert jelly
    assert jelly.ingredients == ("Petrolatum",)
    assert search("히알루")[0] == term
    assert search("  ") == []


# ---------- 추천


FULL = "정제수, 글리세린, 소듐하이알루로네이트, 페녹시에탄올"
SCENTED = "Aqua, Glycerin, Sodium Hyaluronate, Parfum, Limonene"
PLAIN = "정제수, 글리세린, 세라마이드엔피"
MAYBE = "정제수, 글리세린, [+/- 향료, 소듐하이알루로네이트]"
STRANGE = "정제수, 소듐하이알루로네이트, 처음 보는 추출물"
PART = "정제수, 소듐하이알루로네이트"


def cosmetic(
    session: Session,
    name: str,
    raw: str | None,
    complete: bool = True,
    category: str = "skincare",
    **overrides: Any,
) -> UUID:
    product_id = uuid4()
    session.add(
        product(
            id=product_id,
            name=name,
            attributes=attributes(category, None),
            **{"kind": ProductKind.VIRTUAL_SELLER} | overrides,
        )
    )
    session.flush()
    if raw is not None:
        store.put(session, product_id, raw, complete=complete, source=SAMPLE)
    session.commit()
    return product_id


@pytest.fixture
def shelf(session: Session) -> None:
    cosmetic(session, "무향 세럼", FULL)
    cosmetic(session, "향 세럼", SCENTED)
    cosmetic(session, "크림", PLAIN)
    cosmetic(session, "색조", MAYBE, category="lip")
    cosmetic(session, "모르는 성분이 든 세럼", STRANGE)
    cosmetic(session, "일부만 적힌 세럼", PART, complete=False)
    cosmetic(session, "전성분 없는 세럼", None)
    cosmetic(session, "합성 상품", FULL, kind=ProductKind.SYNTHETIC)
    session.add(product(name="셔츠"))
    session.commit()


def test_괄호_안에만_적힌_성분도_뺀다(client: TestClient, session: Session) -> None:
    cosmetic(session, "세럼", "Aqua, Parfum (Limonene, Linalool)")
    assert shown(ask(client)) == {"세럼"}
    assert ask(client, ("exclude", "리모넨"))["total"] == 0


def test_제외한_성분은_괄호_안에_어떻게_적혀도_나오지_않는다(
    client: TestClient, session: Session
) -> None:
    cosmetic(session, "쉼표", "Aqua, Parfum (Limonene, Linalool)")
    cosmetic(session, "접속사", "Aqua, Parfum (Limonene and Linalool)")
    cosmetic(session, "설명", "Aqua, Parfum (contains Limonene)")
    cosmetic(session, "물", "Aqua")
    data = ask(client, ("exclude", "리모넨"))
    assert shown(data) == {"물"}
    assert data["unverified"] == 1  # "설명"은 나누지 못해 확인하지 못한 것으로 센다
    assert shown(ask(client, ("include", "리모넨"))) == {"쉼표", "접속사"}


def test_예전에_잘못_나눈_전성분도_다시_읽으면_고쳐진다(
    client: TestClient, session: Session
) -> None:
    product_id = cosmetic(session, "접속사", "Aqua, Parfum (Limonene and Linalool)")
    session.execute(  # 접속사를 나누지 못하던 때에 저장한 모양
        delete(ProductIngredient).where(ProductIngredient.product_id == product_id)
    )
    session.add_all(
        ProductIngredient(
            product_id=product_id,
            position=i,
            raw_name=raw,
            ingredient=inci,
            may_contain=False,
        )
        for i, (raw, inci) in enumerate(
            [("Aqua", "Water"), ("Parfum (Limonene and Linalool)", "Parfum")]
        )
    )
    session.commit()
    assert shown(ask(client, ("exclude", "리모넨"))) == {"접속사"}

    assert store.rematch(session) == 1
    assert store.rematch(session) == 0
    assert shown(ask(client, ("exclude", "리모넨"))) == set()


def test_이름을_절반_이상_알아본_제품을_센다() -> None:
    known, strange = ("Aqua", "Water"), ("처음 보는 것", None)

    text = report([[strange, strange], [known, strange], [known, known], []])

    assert "이름을 절반 이상 알아본 제품: 2개" in text
    assert "이름을 모두 알아본 제품: 1개" in text


def ask(client: TestClient, *changes: tuple[str, str], **conditions: Any) -> Any:
    response = client.post(
        URL,
        json={
            "conditions": conditions,
            "changes": [{"op": op, "value": value} for op, value in changes],
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def shown(data: Any) -> set[str]:
    return {item["product"]["name"] for item in data["items"]}


def test_넣고_뺄_성분을_지킨다(client: TestClient, shelf: None) -> None:
    wanted = ask(client, ("include", "히알루론산"))
    assert shown(wanted) == {"무향 세럼", "향 세럼", "모르는 성분이 든 세럼"}

    both = ask(client, ("include", "히알루론산"), ("exclude", "향료"))
    assert shown(both) == {"무향 세럼"}
    assert both["items"][0]["reasons"] == [
        "등록된 전성분에 히알루론산이 있어요: 소듐하이알루로네이트",
        "등록된 전성분에서 향료를 찾지 못했어요",
    ]


def test_전성분을_확인하지_못한_상품은_조건을_충족했다고_나오지_않는다(
    client: TestClient, shelf: None
) -> None:
    every = ask(client)
    assert shown(every).isdisjoint({"일부만 적힌 세럼", "전성분 없는 세럼"})
    assert every["unverified"] == 2

    # 모르는 이름이 섞이면 뺄 성분이 없다고 말할 수 없다
    without = ask(client, ("exclude", "향료"))
    assert shown(without) == {"무향 세럼", "크림"}
    assert without["unverified"] == 3
    # 들어 있을 수 있다고 적힌 것은 넣을 성분으로 세지 않는다
    assert "색조" not in shown(ask(client, ("include", "히알루론산")))


def test_어떤_조건을_골라도_어긴_상품이_나오지_않는다(
    client: TestClient, session: Session
) -> None:
    """추천 코드와 따로, 적힌 이름만 보고 답을 만들어 모든 조합을 대조한다."""
    pool = ["글리세린", "소듐하이알루로네이트", "향료", "리모넨", "에탄올", "낯선 이름"]
    truth: dict[str, set[str]] = {}
    for size in range(1, len(pool) + 1):
        for picked in combinations(pool, size):
            name = "+".join(picked)
            cosmetic(session, name, ", ".join(("정제수", *picked)))
            truth[name] = set(picked)
    means = {
        "히알루론산": {"소듐하이알루로네이트"},
        "향료": {"향료", "리모넨"},
        "알코올": {"에탄올"},
        "글리세린": {"글리세린"},
    }
    checked = 0
    for include in [*means, None]:
        for exclude in [*means, None]:
            if include == exclude and include:
                continue
            changes = [("include", include)] if include else []
            changes += [("exclude", exclude)] if exclude else []
            for skin_type in (None, "sensitive"):
                extra = [("skin_type", skin_type)] if skin_type else []
                data = ask(client, *changes, *extra)
                right = {
                    name
                    for name, has in truth.items()
                    if (include is None or has & means[include])
                    and (
                        exclude is None
                        or not (has & means[exclude] or "낯선 이름" in has)
                    )
                }
                assert data["total"] == len(right)
                assert shown(data) <= right
                checked += 1
    assert checked == 42


def test_피부_타입은_순서에만_쓰고_상품을_빼지_않는다(
    client: TestClient, shelf: None
) -> None:
    every = ask(client)
    names = [item["product"]["name"] for item in every["items"]]
    for skin_type in SkinType:
        data = ask(client, ("skin_type", skin_type))
        assert shown(data) == set(names)
        assert data["total"] == every["total"]

    dry = [i["product"]["name"] for i in ask(client, ("skin_type", "dry"))["items"]]
    assert dry[-1] == "색조"  # 앞에 둘 성분이 "들어 있을 수 있음"뿐이다
    assert dry[0] in {"무향 세럼", "향 세럼", "크림", "모르는 성분이 든 세럼"}
    sensitive = ask(client, ("skin_type", "sensitive"))["items"]
    assert {i["product"]["name"] for i in sensitive[-2:]} == {"향 세럼", "색조"}
    assert sensitive[-1]["reasons"] == ["민감성을 골라 뒤에 뒀어요: 향료"]
    combination = ask(client, ("skin_type", "combination"))["items"]
    assert [i["product"]["name"] for i in combination] == names
    assert all(item["reasons"] == [] for item in combination)


def test_내_정보의_피부_타입을_화장품_추천에_그대로_쓴다(shelf: None) -> None:
    me = member("a@example.com")
    agree(me)
    for skin_type in SkinType:
        saved = me.put("/api/me/skin-type", json={"skin_type": skin_type}).json()
        assert ask(me, **saved)["conditions"]["skin_type"] == skin_type
    # 두 모듈이 따로 정의하면 이름이 갈라져 화면의 타입이 깨진다
    names = me.get("/openapi.json").json()["components"]["schemas"]
    assert {name for name in names if name.endswith("SkinType")} == {
        "SkinType",
        "MySkinType",
        "PickSkinType",
    }


def test_앞에_두는_것은_스킨케어에만_쓴다(client: TestClient, session: Session) -> None:
    cosmetic(session, "보습 크림", PLAIN)
    cosmetic(session, "틴트", PLAIN, category="lip")  # 나중에 등록해 원래는 앞에 온다
    tint, cream = ask(client)["items"]
    assert (tint["product"]["name"], cream["product"]["name"]) == ("틴트", "보습 크림")
    cream, tint = ask(client, ("skin_type", "dry"))["items"]
    assert cream["reasons"] == ["건성을 골라 앞에 뒀어요: 세라마이드"]
    assert (tint["product"]["name"], tint["reasons"]) == ("틴트", [])


def test_피부_타입으로_뒤로_밀린_상품도_이어서_볼_수_있다(
    client: TestClient, session: Session
) -> None:
    for number in range(30):
        cosmetic(session, f"세럼 {number}", SCENTED if number % 2 else PLAIN)
    for skin_type in (None, *SkinType):
        names: list[str] = []
        for _ in range(2):  # 한 번에 24개라 두 번이면 끝난다
            body = {"conditions": {"skin_type": skin_type}, "offset": len(names)}
            data = client.post(URL, json=body).json()
            names += [item["product"]["name"] for item in data["items"]]
        assert sorted(names) == sorted(f"세럼 {number}" for number in range(30))


def test_조건을_이어_말하면_바뀐_것만_고친다(client: TestClient, shelf: None) -> None:
    first = ask(
        client,
        ("skin_type", "dry"),
        ("include", "히알루론산"),
        ("category", "skincare"),
    )
    second = client.post(
        URL,
        json={
            "conditions": first["conditions"],
            "changes": [{"op": "exclude", "value": "향료"}],
        },
    ).json()
    assert second["conditions"] == first["conditions"] | {
        "exclude": [find_term("향료").key]  # type: ignore[union-attr]
    }
    assert shown(second) == {"무향 세럼"}

    third = client.post(
        URL,
        json={
            "conditions": second["conditions"],
            "changes": [
                {"op": "forget", "value": "히알루론산"},
                {"op": "exclude", "value": "세상에 없는 성분"},
            ],
        },
    ).json()
    assert third["conditions"]["include"] == []
    assert third["unknown"] == ["세상에 없는 성분"]
    assert shown(third) == {"무향 세럼", "크림"}


@pytest.mark.parametrize(
    ("said", "changes", "unknown"),
    [
        (
            "건성이고 향료 빼고 히알루론산 넣어 줘",
            ["skin_type dry", "exclude fragrances", "include hyaluronics"],
            [],
        ),
        ("향료빼고 무알코올로", ["exclude fragrances", "exclude alcohols"], []),
        ("실리콘 안 들어간 샴푸", ["exclude silicones", "category haircare"], []),
        ("비타민 C 든 크림", ["include vitamin_c", "category skincare"], []),
        ("Sodium Lauryl Sulfate 없는 거", ["exclude Sodium Lauryl Sulfate"], []),
        ("세라마이드로 찾아 줘", ["include ceramides"], []),
        ("향료는 상관없어", ["forget fragrances"], []),
        ("설페이트 빼지 마", ["forget sulfates"], []),
        ("레티놀 넣지 마", ["exclude Retinol"], []),
        ("피부 타입은 상관없어", ["skin_type None"], []),
        ("처음부터 다시", ["reset None"], []),
        # 알아듣지 못한 말을 버리면 뺀 줄 알게 된다
        ("파라벤이랑 에센셜오일 빼 줘", ["exclude parabens"], ["에센셜오일"]),
        ("립은 말고 크림", ["category skincare"], ["립은 말고"]),
        ("히알루론산", [], ["hyaluronics"]),  # 넣을지 뺄지 말하지 않았다
        # 뒤에 오는 부정이 뜻을 뒤집는다
        ("향료 들어 있는 건 빼 줘", ["exclude fragrances"], []),
        ("향료 들어간 건 싫어", ["exclude fragrances"], []),
        ("향료가 들어가지 않은 거", ["exclude fragrances"], []),
        ("향료 포함 안 된 거", ["exclude fragrances"], []),
        ("향료 넣고 싶지 않아", ["exclude fragrances"], []),
        ("향료 있는 거 말고", ["exclude fragrances"], []),
        ("향료는 안 돼", ["exclude fragrances"], []),
        (
            "향료랑 알코올은 있으면 안 돼",
            ["exclude fragrances", "exclude alcohols"],
            [],
        ),
        # 두 번 뒤집으면 넣는 것이다
        ("향료 없으면 안 돼", ["include fragrances"], []),
        ("향료 안 들어간 건 싫어", ["include fragrances"], []),
        ("향료 있으면 좋겠어", ["include fragrances"], []),
        # 빼지 말라는 것은 조건을 지우는 것이다
        ("향료 빼면 안 돼", ["forget fragrances"], []),
        ("향료 뺄 필요 없어", ["forget fragrances"], []),
        ("향료 포함 안 해도 돼", ["forget fragrances"], []),
        # 한 문장에 넣을 것과 뺄 것이 함께 있다
        (
            "향료 포함하지 말고 세라마이드 넣어 줘",
            ["exclude fragrances", "include ceramides"],
            [],
        ),
        (
            "세라마이드는 있으면 좋겠고 향료는 포함하지 마",
            ["include ceramides", "exclude fragrances"],
            [],
        ),
        (
            "세라마이드 많이 든 촉촉한 크림",
            ["include ceramides", "category skincare"],
            ["많", "촉촉한"],
        ),
        # 넣어 달라는 말인지 알 수 없으면 조건을 고치지 않고 되묻는다
        ("향료 있으면 가려워", [], ["fragrances", "가려워"]),
        ("향료 필요 없어", [], ["fragrances"]),
        ("향료 포함 여부 알려 줘", [], ["fragrances", "여부"]),
        ("향료 들어 있어?", [], ["fragrances"]),
        ("향료 든 크림 말고", [], ["fragrances", "크림 말고"]),
        # 성분을 말하지 않고 피부와 종류만 말한다
        (
            "건조한 스킨 케어용품 추천해 줘",
            ["skin_type dry", "category skincare"],
            [],
        ),
        ("", [], []),
    ],
)
def test_말을_조건의_변화로_바꾼다(
    said: str, changes: list[str], unknown: list[str]
) -> None:
    heard = understand(said)
    assert [f"{change.op} {change.value}" for change in heard.changes] == changes
    assert heard.unknown == unknown


@pytest.mark.parametrize(
    ("said", "include", "exclude", "names"),
    [
        ("향료 빼 줘", [], ["fragrances"], {"물"}),
        ("향료 포함하지 마", [], ["fragrances"], {"물"}),
        ("향료가 있으면 안 돼", [], ["fragrances"], {"물"}),
        ("향료 포함해 줘", ["fragrances"], [], {"향"}),
    ],
)
def test_부정문으로_말해도_뺄_성분이_든_상품이_나오지_않는다(
    client: TestClient,
    session: Session,
    said: str,
    include: list[str],
    exclude: list[str],
    names: set[str],
) -> None:
    cosmetic(session, "향", "Water, Parfum")
    cosmetic(session, "물", "Water")
    before = {"exclude": ["alcohols"], "skin_type": "dry"}

    data = client.post(URL, json={"said": said}).json()
    after = client.post(URL, json={"conditions": before, "said": said}).json()

    assert (data["conditions"]["include"], data["conditions"]["exclude"]) == (
        include,
        exclude,
    )
    assert shown(data) == names
    assert data["unknown"] == []
    # 앞에서 정한 다른 조건은 그대로다
    assert after["conditions"]["exclude"] == ["alcohols", *exclude]
    assert after["conditions"]["skin_type"] == "dry"


def test_말로_조건을_이어_간다(client: TestClient, shelf: None) -> None:
    conditions: dict[str, Any] = {}

    def say(said: str) -> dict[str, Any]:
        response = client.post(URL, json={"conditions": conditions, "said": said})
        assert response.status_code == 200
        body: dict[str, Any] = response.json()
        conditions.update(body["conditions"])
        return body

    first = say("건성이고 향료 빼 줘")
    assert (conditions["skin_type"], conditions["exclude"]) == ("dry", ["fragrances"])
    second = say("알코올도 빼고 히알루론산 넣어 줘")
    assert conditions["exclude"] == ["fragrances", "alcohols"]
    assert conditions["include"] == ["hyaluronics"]
    assert second["total"] <= first["total"]
    third = say("향료는 상관없고 에센셜오일은 빼 줘")
    assert conditions["exclude"] == ["alcohols"]
    assert conditions["skin_type"] == "dry"  # 말하지 않은 조건은 그대로다
    assert third["unknown"] == ["에센셜오일"]
    say("처음부터 다시")
    assert conditions["exclude"] == conditions["include"] == []
    assert conditions["skin_type"] is None


def test_나중에_말한_조건이_이긴다() -> None:
    def said(op: Op, value: str | None = None) -> Change:
        return Change(op=op, value=value)

    fragrance = find_term("향료")
    assert fragrance
    before = Conditions(include=[fragrance.key], skin_type=SkinType.OILY)
    after = apply(before, [said(Op.EXCLUDE, "fragrance"), said(Op.EXCLUDE, "향료")])
    assert after.conditions.include == []
    assert after.conditions.exclude == [fragrance.key]
    assert after.conditions.skin_type is SkinType.OILY
    assert before.include == [fragrance.key]  # 앞의 조건을 고치지 않는다
    assert apply(before, [said(Op.SKIN_TYPE)]).conditions.skin_type is None
    assert apply(before, [said(Op.RESET)]).conditions == Conditions()
    wrong = apply(before, [said(Op.SKIN_TYPE, "용"), said(Op.CATEGORY, "outer")])
    assert (wrong.conditions, wrong.unknown) == (before, ["용", "outer"])


def test_조건이_너무_많으면_더하지_않고_알려_준다(client: TestClient) -> None:
    keys = [key for key in TERMS if key not in GROUPS]
    full = ask(client, ("exclude", keys[20]), exclude=keys[:20])
    assert full["conditions"]["exclude"] == keys[:20]
    assert full["unknown"] == [keys[20]]
    moved = ask(client, ("include", keys[0]), exclude=keys[:20])
    assert moved["conditions"]["include"] == [keys[0]]
    assert moved["unknown"] == []


def test_형식에_맞지_않는_조건은_받지_않는다(client: TestClient, shelf: None) -> None:
    for conditions in (
        {"include": ["없는 열쇠"]},
        {"skin_type": "none"},
        {"category": "outer"},
        {"exclude": ["Water"] * 21},
        {"price": 1},
    ):
        assert client.post(URL, json={"conditions": conditions}).status_code == 422
    assert client.get("/api/cosmetics/ingredients?q=").status_code == 422


def test_효능을_보장하거나_치료를_뜻하는_말을_쓰지_않는다(
    client: TestClient, shelf: None
) -> None:
    said = [
        reason
        for term in TERMS.values()
        for reason in (present(term, term.ingredients), absent(term))
    ]
    for skin_type in SkinType:
        for item in ask(client, ("skin_type", skin_type))["items"]:
            said += item["reasons"]
    assert any(SKIN_NAMES[SkinType.SENSITIVE] in reason for reason in said)
    # 한글 이름이 없는 성분은 포장에 적힌 이름 그대로라서(Sodium DNA) 이름은 보지 않는다
    labels = sorted(
        (i.inci for i in INGREDIENTS.values() if i.inci == i.korean),
        key=len,
        reverse=True,
    )
    names = re.compile("|".join(map(re.escape, labels)))
    without = {names.sub("", reason) for reason in said}
    assert {text: forbidden(text) for text in without if forbidden(text)} == {}

    for claim in (
        "여드름을 치료해요",
        "아토피에 좋아요",
        "피부 재생을 도와요",
        "100% 안전해요",
        "부작용이 없어요",
        "피부과 전문의가 추천한 성분이에요",
        "주름이 사라져요",
        "향료 무첨가",
        "Paraben-free",
        "無(무) 스테로이드",  # 여기부터 식약처 지침과 위반 사례에 나온 말
        "식품의약품안전처 허가, 인증을 받은 제품임",
        "의사가 공동 개발한 화장품",
        "자외선을 차단해요",
        "피부 장벽을 강화해요",
        "바르는 보톡스",
        "고기능성 원료가 들었어요",
    ):
        assert forbidden(claim), claim
    for plain in ("조건 선택을 고쳤어요", "프리지아 향을 골라 봤어요", "Freesia"):
        assert forbidden(plain) == [], plain


def research(item: Any) -> dict[str, Any]:
    return {found["name"]: found for found in item["research"]}


def test_추천_이유에_나온_성분의_논문이_제목과_링크로_붙는다(
    client: TestClient, session: Session
) -> None:
    cosmetic(session, "크림", "정제수, 글리세린, 우레아, 향료")
    [item] = ask(client, ("include", "우레아"))["items"]
    urea = research(item)["우레아"]
    assert "농도나 제형은 이 상품과 다를 수 있어요" in urea["note"]
    # 목록에 있는 논문을 그대로, 빠짐없이 보여 준다
    expected = {s.pmid: s for s in STUDIES if "Urea" in s.tested}
    assert len(urea["studies"]) == len(expected) > 1
    for study in urea["studies"]:
        listed = expected[study["url"].rstrip("/").rpartition("/")[2]]
        assert study["url"] == f"https://pubmed.ncbi.nlm.nih.gov/{listed.pmid}/"
        assert (study["title"], study["finding"]) == (listed.title, listed.finding)
        assert (study["amount"], study["form"]) == (listed.amount, listed.form)

    # 이유에 나오지 않은 성분(글리세린)과 뺀 성분의 논문은 붙이지 않는다
    assert ask(client)["items"][0]["research"] == []
    assert ask(client, ("exclude", "알코올"))["items"][0]["research"] == []
    # 피부 타입 때문에 앞뒤로 둔 성분도 이유에 나오므로 붙인다. 같은 성분은 한 번만 붙인다
    [dry] = ask(client, ("include", "우레아"), ("skin_type", "dry"))["items"]
    assert [found["name"] for found in dry["research"]] == ["우레아"]
    [sensitive] = ask(client, ("skin_type", "sensitive"))["items"]
    assert [found["name"] for found in sensitive["research"]] == ["향료"]


def test_차이가_없었던_연구를_빼지_않고_앞에_보여_준다(
    client: TestClient, session: Session
) -> None:
    cosmetic(session, "크림", "정제수, 우레아")
    [item] = ask(client, ("include", "우레아"))["items"]
    outcomes = [study["outcome"] for study in research(item)["우레아"]["studies"]]
    listed = [s.outcome for s in STUDIES if "Urea" in s.tested]
    assert outcomes.count("none") == listed.count(Outcome.NONE) > 0
    assert outcomes.count("mixed") == listed.count(Outcome.MIXED) > 0
    first_difference = outcomes.index("difference")
    assert not {"none", "mixed"} & set(outcomes[first_difference:])


def test_관련_논문이_없으면_없다고_나온다(client: TestClient, session: Session) -> None:
    cosmetic(session, "크림", "정제수, 스쿠알란")
    [item] = ask(client, ("include", "스쿠알란"))["items"]
    assert item["research"] == [
        {
            "name": "스쿠알란",
            "note": "확인해 둔 논문 가운데 스쿠알란 연구가 없어요",
            "studies": [],
        }
    ]


def test_연구에_쓴_성분이_상품에_든_것과_다르면_알린다(
    client: TestClient, session: Session
) -> None:
    cosmetic(session, "세럼", "정제수, 소듐하이알루로네이트")
    [item] = ask(client, ("include", "히알루론산"))["items"]
    told = (
        "연구에 쓴 성분: 하이알루로닉애씨드. 이 상품에 적힌 성분: 소듐하이알루로네이트"
    )
    for study in research(item)["히알루론산"]["studies"]:
        assert study["cautions"][0] == told

    # 상품에 든 바로 그 성분의 연구가 앞에 온다
    cosmetic(session, "레티날 크림", "정제수, 레티날")
    [item] = ask(client, ("include", "레티노이드"))["items"]
    same = [
        not any("연구에 쓴 성분:" in told for told in study["cautions"])
        for study in research(item)["레티노이드"]["studies"]
    ]
    assert same == sorted(same, reverse=True)
    assert 0 < sum(same) < len(same)


def test_논문_목록은_사전에_있는_성분을_가리키고_쓰면_안_되는_말이_없다() -> None:
    assert len(STUDIES) >= 30
    assert len({(s.pmid, s.tested) for s in STUDIES}) == len(STUDIES)
    said = [OTHER_PRODUCT, *OUTCOMES.values()]
    said += [no_research(term) for term in TERMS.values() if term.key in GROUPS]
    for study in STUDIES:
        assert study.pmid.isdigit()
        assert set(study.tested) <= INGREDIENTS.keys(), study.pmid
        assert set(study.about) <= TERMS.keys(), study.pmid
        assert study.tested or study.about, study.pmid
        # 논문 제목은 원문이라 고치지 않는다. 우리가 쓴 말만 본다
        said += [
            study.finding,
            study.who,
            *filter(None, (study.amount, study.form, study.control, study.caution)),
        ]
        if study.tested:
            said.append(other_ingredient(study.tested, study.tested))
    assert {text: forbidden(text) for text in said if forbidden(text)} == {}
    # 순서를 정하는 성분은 모두 논문이 있다
    for rule in RULES.values():
        for name in (*rule.first, *rule.last):
            assert find(TERMS[name], ()), name


def test_원문과_출처를_남기고_이름_사전을_고치면_다시_묶는다(
    session: Session, client: TestClient
) -> None:
    product_id = cosmetic(session, "세럼", STRANGE)
    saved = session.get_one(IngredientList, product_id)
    assert (saved.raw, saved.source) == (STRANGE, SAMPLE)
    [item] = ask(client)["items"]
    assert [i["name"] for i in item["ingredients"]][-1] is None
    assert item["ingredients"][-1]["raw_name"] == "처음 보는 추출물"
    assert item["source"]["sample"] is True

    row = session.scalars(
        select(ProductIngredient).where(ProductIngredient.position == 0)
    ).one()
    row.ingredient = None  # 사전에 없던 때에 묶은 것
    session.commit()
    assert store.rematch(session) == 1
    assert store.rematch(session) == 0  # 바뀐 것이 없으면 건드리지 않는다
    assert ask(client)["items"][0]["ingredients"][0]["name"] == "정제수"

    # 다시 넣으면 앞의 것이 남지 않는다
    store.put(session, product_id, PLAIN, complete=True, source=SAMPLE)
    session.commit()
    assert len(ask(client)["items"][0]["ingredients"]) == 3
    store.put(session, product_id, " ", complete=True, source=SAMPLE)
    session.commit()
    assert ask(client)["unverified"] == 1
    with pytest.raises(ValueError, match="모르는 출처"):
        store.put(session, product_id, PLAIN, complete=True, source="어딘가")
