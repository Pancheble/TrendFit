"""전성분의 출처와 화면에 보일 표시. 새 출처는 이용 조건을 확인한 뒤 여기에 더한다."""

from typing import NamedTuple


class Source(NamedTuple):
    label: str
    license: str | None = None
    license_url: str | None = None


SAMPLE = "sample"
OPEN_BEAUTY_FACTS = "open_beauty_facts"

SOURCES = {
    # 가상 입점사 상품이라 전성분도 지어낸 것이다. 확보한 제품 수에 넣지 않는다
    SAMPLE: Source("견본(지어낸 전성분)"),
    OPEN_BEAUTY_FACTS: Source(
        "Open Beauty Facts",
        "ODbL 1.0",
        "https://opendatacommons.org/licenses/odbl/1-0/",
    ),
}
