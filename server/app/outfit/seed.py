"""사람이 미리 묶은 코디. 가상 입점사 상품(catalog/virtual.py)의 이름으로 고른다."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.catalog.virtual import stable_id
from app.outfit.models import Outfit, OutfitItem

# 첫 번째는 시연용이다
OUTFITS: dict[str, tuple[str, ...]] = {
    "가죽 재킷 코디": (
        "레더 블랙 블루종",
        "울 화이트 니트",
        "데님 블랙 미니 스커트",
        "14호 핑크 글로우 틴트",
    ),
    "단정한 출근 코디": (
        "울 블랙 코트",
        "코튼 네이비 셔츠",
        "울 그레이 슬랙스",
        "레더 블랙 로퍼",
    ),
    "편한 주말 코디": (
        "플리스 베이지 후리스 집업",
        "코튼 베이지 반소매 티셔츠",
        "데님 블루 청바지",
        "나일론 화이트 스니커즈",
    ),
    "학교 가는 데님 코디": (
        "데님 블루 블루종",
        "코튼 그레이 반소매 티셔츠",
        "데님 블랙 청바지",
    ),
    "차분한 모임 코디": (
        "코튼 네이비 싱글 재킷",
        "코튼 베이지 셔츠",
        "리넨 네이비 롱 스커트",
        "32호 핑크 매트 립스틱",
    ),
    "분홍 데이트 코디": (
        "리넨 핑크 싱글 재킷",
        "리넨 화이트 셔츠 2",
        "코튼 화이트 롱 스커트",
        "35호 핑크 벨벳 틴트",
    ),
    "한겨울 패딩 코디": (
        "나일론 카키 패딩",
        "코튼 블루 후드",
        "데님 네이비 청바지",
        "레더 화이트 앵클 부츠",
    ),
    "네이비 한 톤 코디": (
        "데님 네이비 블루종 2",
        "코튼 블루 셔츠",
        "데님 네이비 청바지 4",
    ),
    "회색 미니멀 코디": (
        "울 그레이 싱글 재킷",
        "코튼 그레이 셔츠",
        "폴리 화이트 슬랙스",
        "레더 그레이 로퍼",
    ),
    "가을 브라운 코디": (
        "울 브라운 코트 2",
        "코튼 브라운 니트",
        "울 베이지 슬랙스",
        "26호 브라운 크림 립스틱",
    ),
    "가벼운 나들이 코디": (
        "리넨 카키 싱글 재킷",
        "코튼 베이지 반소매 티셔츠 2",
        "코튼 카키 쇼츠",
        "나일론 브라운 스니커즈",
    ),
    # 니트가 품절이다. 품절을 빼고 담는 흐름을 볼 수 있다
    "포근한 브라운 코디": (
        "플리스 브라운 후리스 집업",
        "울 브라운 니트",
        "울 브라운 슬랙스",
        "비건 레더 브라운 로퍼",
    ),
}


def seed_outfits(session: Session, products: list[Product]) -> None:
    """없는 코디만 넣는다. 상품을 넣은 뒤에 부른다."""
    ids = {product.name: product.id for product in products}
    existing = set(session.scalars(select(Outfit.id)))
    for position, (name, names) in enumerate(OUTFITS.items()):
        outfit_id = stable_id(f"outfit:{name}")
        if outfit_id in existing:
            continue
        items = [OutfitItem(position=i, product_id=ids[n]) for i, n in enumerate(names)]
        session.add(Outfit(id=outfit_id, name=name, position=position, items=items))
