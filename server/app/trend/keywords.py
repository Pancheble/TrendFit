"""판정할 후보 키워드. 목록은 팀이 정하고 keywords.json에서 고친다."""

from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

PATH = Path(__file__).with_name("keywords.json")
Word = Annotated[str, Field(min_length=1, max_length=50)]


class Keyword(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Word  # 화면에 보이는 이름
    # 함께 세는 검색어. 규격은 20개, 안내 문서는 5개까지라고 해서 적은 쪽을 따른다
    words: Annotated[tuple[Word, ...], Field(min_length=1, max_length=5)]
    # 관련 상품을 이름에서 찾을 때만 더 쓰는 말. 데이터랩에는 묻지 않는다
    products: tuple[Word, ...] = ()


class KeywordFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str
    keywords: list[Keyword]


def load(path: Path = PATH) -> list[Keyword]:
    keywords = KeywordFile.model_validate_json(path.read_text("utf-8")).keywords
    names = [keyword.name for keyword in keywords]
    if len(names) != len(set(names)):
        raise ValueError("이름이 같은 키워드가 있다")
    return keywords
