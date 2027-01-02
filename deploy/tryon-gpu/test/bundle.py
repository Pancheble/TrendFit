"""시험에 쓸 작은 묶음을 만든다. 색칠한 네모뿐이라 진짜 사진이 필요 없다.

python bundle.py <새 폴더>
"""

import json
import shutil
import sys
from pathlib import Path

from PIL import Image

HERE, folder = Path(__file__).parents[1], Path(sys.argv[1])
for name in ("people", "clothes"):
    (folder / name).mkdir(parents=True)
Image.new("RGB", (288, 384), "white").save(folder / "people/one.png")
for color in ("navy", "olive", "maroon"):
    Image.new("RGB", (60, 80), color).save(folder / f"clothes/{color}.png")


def work(
    key: str, stage: str, after: str | None, color: str, slot: str
) -> dict[str, str | None]:
    return {
        "key": key,
        "stage": stage,
        "after": after,
        "start": None if after else "people/one.png",
        "photo": f"clothes/{color}.png",
        "slot": slot,
        "prompt": "",
        "label": key,
    }


images = [
    work("top", "first", None, "navy", "top"),
    work("top-bottom", "rest", "top", "olive", "bottom"),  # 앞에서 만든 것에서 잇는다
    work("other", "rest", None, "maroon", "top"),
    work("removed", "rest", None, "olive", "bottom"),  # run.sh가 go 전에 뺀다
]
(folder / "jobs.json").write_text(
    json.dumps({"name": "fake", "images": images}), "utf-8"
)
for name in ("dress.py", "gpu.sh", "stack.yaml"):
    # 윈도우의 줄바꿈이 섞이면 서버에서 안 돈다
    (folder / name).write_bytes((HERE / name).read_bytes().replace(b"\r\n", b"\n"))
packed = shutil.make_archive(f"{folder}-packed", "zip", folder)
shutil.move(packed, folder / "tryon-gpu.zip")
