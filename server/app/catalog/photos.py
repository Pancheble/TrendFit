"""상품 사진 파일. 직접 그린 그림(images/)과 공급처에서 받은 사진(data/photos/)을 읽는다.

받은 사진은 레포에 없다. ponytail: 디스크에 둔다. S3가 생기면(#34) 여기서 바꾼다.
"""

import hashlib
import os
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException, HTTPSConnection
from io import BytesIO
from pathlib import Path
from threading import Lock
from urllib.error import HTTPError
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
AGENT = {"User-Agent": "catalog-import/1.0"}

# Open Beauty Facts 사진은 대량 다운로드용 저장소에서 먼저 찾고, 거기 없을 때만
# 사진 서버에서 받는다. 사진 서버는 한 번에 한 장씩 받아 달라고 안내한다
OBF_BUCKET = "https://openfoodfacts-images.s3.eu-west-3.amazonaws.com/data/"
obf_server = HTTPSConnection("images.openbeautyfacts.org", timeout=30)
one_at_a_time = Lock()


def file_of(url: str) -> Path:
    """상품의 image_url이 가리키는 파일. 폴더 밖을 가리키면 ValueError다."""
    for prefix, folder in ((DRAWN_URL, DRAWN), (PHOTOS_URL, PHOTOS)):
        if url.startswith(prefix):
            path = (folder / url.removeprefix(prefix)).resolve()
            if path.is_relative_to(folder.resolve()):
                return path
    raise ValueError(f"상품 사진 주소가 아니다: {url}")


def local(url: str) -> Path:
    """상품 사진 주소의 파일. 바깥 주소면 받아 둔 자리다(fitting.py가 받는다)."""
    if url.startswith("https://"):
        name = hashlib.sha256(url.encode()).hexdigest()[:32]
        return PHOTOS / "outside" / f"{name}.jpg"
    return file_of(url)


def save(url: str, data: bytes) -> None:
    """바깥 사진을 `local` 자리에 둔다. 쓰다 멈춰도 반쪽 파일이 남지 않는다."""
    path = local(url)
    path.parent.mkdir(parents=True, exist_ok=True)
    half = path.with_suffix(".part")
    half.write_bytes(data)
    half.replace(path)


def load(url: str) -> bytes:
    """상품 사진을 읽는다. 태깅(#98)과 입어 보기가 함께 쓴다.

    파일이 없으면 OSError, 열리지 않는 사진이면 ValueError다. 바깥 주소도 받아 둔
    파일만 읽는다. 여기서 받으면 요청 한 번이 남의 서버 속도에 묶인다.
    """
    data = local(url).read_bytes()
    try:
        with Image.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as image:
            image.load()
    except (OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError(f"열리지 않는 사진이다: {url}") from error
    return data


def fetch(url: str) -> bytes:
    request = Request(url, headers=AGENT)
    with urlopen(request, timeout=30) as response:
        data: bytes = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("사진이 너무 크다")
    return data


def fetch_from_obf_server(path: str) -> bytes:
    with one_at_a_time:
        for last in (False, True):  # 쉬는 동안 연결이 끊겼으면 한 번 더
            try:
                obf_server.request("GET", f"/images/products/{path}", headers=AGENT)
                response = obf_server.getresponse()
                data: bytes = response.read(MAX_BYTES + 1)
                break
            except (OSError, HTTPException) as failure:
                obf_server.close()
                if last:
                    raise OSError(f"{type(failure).__name__}: {failure}") from failure
        if response.status != 200 or len(data) > MAX_BYTES:
            obf_server.close()
    if response.status in (403, 429):
        raise RuntimeError(
            f"사진 서버가 거절했어요({response.status}). "
            "나중에 --from photos로 이어서 받아요"
        )
    if response.status != 200:
        raise OSError(f"HTTP Error {response.status}")
    if len(data) > MAX_BYTES:
        raise ValueError("사진이 너무 크다")
    return data


def find(url: str) -> bytes:
    try:
        return fetch(url)
    except HTTPError as failure:
        if failure.code != 404 or not url.startswith(OBF_BUCKET):
            raise
    return fetch_from_obf_server(url.removeprefix(OBF_BUCKET))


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
            data = clean(find(url))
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
