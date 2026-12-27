"""상품 사진 파일. 직접 그린 그림(images/)과 공급처에서 받은 사진(data/photos/)을 읽는다.

받은 사진은 레포에 없다. ponytail: 디스크에 둔다. S3가 생기면(#34) 여기서 바꾼다.
"""

import os
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from urllib.request import Request, urlopen

from PIL import Image

from app.tryon.storage import clean

DRAWN = Path(__file__).parent / "images"
DRAWN_URL = "/api/product-images/"
DATA = Path(os.environ.get("CATALOG_DATA") or Path(__file__).parents[2] / "data")
PHOTOS = DATA / "photos"
PHOTOS_URL = "/api/product-photos/"

MAX_BYTES = 3 * 1024 * 1024  # 우리가 받는 작은 사진은 수십 KB다
WORKERS = 32


def file_of(url: str) -> Path:
    """상품의 image_url이 가리키는 파일. 폴더 밖을 가리키면 ValueError다."""
    for prefix, folder in ((DRAWN_URL, DRAWN), (PHOTOS_URL, PHOTOS)):
        if url.startswith(prefix):
            path = (folder / url.removeprefix(prefix)).resolve()
            if path.is_relative_to(folder.resolve()):
                return path
    raise ValueError(f"상품 사진 주소가 아니다: {url}")


def fetch(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": "catalog-import/1.0"})
    with urlopen(request, timeout=30) as response:
        data: bytes = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("사진이 너무 크다")
    return data


def download(wanted: Iterable[tuple[str, str]]) -> Iterator[tuple[str, str | None]]:
    """(받을 주소, 저장할 이름)을 함께 받아 (이름, 실패한 원인)을 돌려준다.

    이미 있는 파일은 다시 받지 않는다. 받은 파일은 믿지 않고 사진인지 확인해 새로 쓴다.
    """

    def one(pair: tuple[str, str]) -> tuple[str, str | None]:
        url, name = pair
        path = file_of(PHOTOS_URL + name)
        if path.is_file():
            return name, None
        try:
            data = clean(fetch(url))
        except (OSError, ValueError) as failure:
            return name, f"{type(failure).__name__}: {failure}"[:300]
        path.parent.mkdir(parents=True, exist_ok=True)
        half = path.with_suffix(".part")
        half.write_bytes(data)
        half.rename(path)
        return name, None

    with ThreadPoolExecutor(WORKERS) as pool:
        yield from pool.map(one, wanted)


def signature(name: str) -> str:
    """비슷한 사진을 찾는 지문. 앞 64자는 모양(dHash 256비트), 뒤 96자는 색(4x4 RGB)."""
    with Image.open(BytesIO(file_of(PHOTOS_URL + name).read_bytes())) as image:
        rgb = image.convert("RGB")
    gray = rgb.convert("L").resize((17, 16)).tobytes()
    bits = 0
    for y in range(16):
        for x in range(16):
            bits = bits << 1 | (gray[y * 17 + x] > gray[y * 17 + x + 1])
    return f"{bits:064x}{rgb.resize((4, 4)).tobytes().hex()}"
