# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = [
#   "torch==2.16.0",
#   "diffusers==0.44.0",
#   "transformers==5.27.1",
#   "accelerate==1.16.0",
#   "huggingface-hub==2.8.0",
#   "safetensors==0.8.0",
#   "pillow==13.0.0",
# ]
# ///
"""모델 사진에 옷을 한 벌씩 입힌다. GPU 서버에서 돌고, --mock이면 모델 없이 순서만 돈다.

    uv run dress.py --stage first      먼저 볼 것만
    uv run dress.py --stage rest       나머지

할 일은 server/app/tryon/batch.py가 만든 jobs.json에 순서대로 있다. 하의는 상의를 입힌
결과에서 이어서 입힌다. 한 장이 실패하면 그 뒤에 이어질 것만 빼고 계속한다.
"""

import argparse
import hashlib
import json
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

SAME = 12  # 앱(server/app/tryon/backend.py)과 같은 값. 이보다 덜 바뀌면 안 바뀐 것이다


class Flux2Klein:
    def __init__(self, plan) -> None:
        import torch
        from diffusers import Flux2KleinPipeline

        self.torch, self.plan = torch, plan
        self.pipe = Flux2KleinPipeline.from_pretrained(
            plan["repo"], revision=plan["revision"], torch_dtype=torch.bfloat16
        ).to("cuda")
        self.pipe.set_progress_bar_config(disable=True)

    def __call__(self, person, garment, prompt, slot):
        return self.pipe(
            image=[person, garment],
            prompt=prompt,
            width=person.width,
            height=person.height,
            num_inference_steps=self.plan["steps"],
            guidance_scale=self.plan["guidance"],
            generator=self.torch.Generator("cuda").manual_seed(self.plan["seed"]),
        ).images[0]

    def memory(self) -> float:
        return round(self.torch.cuda.max_memory_allocated() / 1e9, 1)


class Mock:
    """옷 사진을 자리에 붙이기만 한다. 결과의 품질은 볼 수 없다."""

    def __init__(self, plan) -> None:
        pass

    def __call__(self, person, garment, prompt, slot):
        width, height = person.width // 3, person.height // 3
        made = person.copy()
        made.paste(garment.resize((width, height)), (width, height // 2 if slot == "top" else height * 3 // 2))
        ImageDraw.Draw(made).text((9, 9), "MOCK", fill="red", font_size=person.width // 14)
        return made

    def memory(self) -> float:
        return 0


def unchanged(before: Image.Image, after: Image.Image) -> bool:
    small = [image.resize((192, 256)) for image in (before, after)]
    return max(ImageChops.difference(*small).convert("L").tobytes()) <= SAME


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["first", "rest"], required=True)
    parser.add_argument("--mock", action="store_true")
    args = parser.parse_args()

    here = Path(__file__).parent
    plan = json.loads((here / "jobs.json").read_text("utf-8"))
    images, saved = Path("out/images"), Path("out/results.json")
    images.mkdir(parents=True, exist_ok=True)
    done = {"name": plan["name"], "images": {}, "errors": {}}
    if saved.is_file():
        done = json.loads(saved.read_text("utf-8"))
    start = time.perf_counter()
    model = (Mock if args.mock else Flux2Klein)(plan)
    done.setdefault("ready", []).append(round(time.perf_counter() - start, 1))
    print(f"모델 준비 {done['ready'][-1]:.0f}초", flush=True)

    def load(path: Path) -> Image.Image:
        with Image.open(path) as image:
            return image.convert("RGB")

    # 앞 단계에서 실패한 것은 다시 해 본다
    todo = [w for w in plan["images"] if w["key"] not in done["images"]]
    todo = [w for w in todo if args.stage == "rest" or w["stage"] == "first"]
    for number, work in enumerate(todo, 1):
        key, before, error = work["key"], work["after"], None
        start = time.perf_counter()
        try:
            if before and before not in done["images"]:
                raise ValueError("앞의 옷을 못 입혔다")
            person = load(images / f"{before}.png" if before else here / work["start"])
            made = model(person, load(here / work["photo"]), work["prompt"], work["slot"]).convert("RGB")
            if made.size != person.size:
                raise ValueError(f"크기가 달라졌다 {person.size} → {made.size}")
            if unchanged(person, made):
                raise ValueError("바뀐 곳이 없다")
        except Exception as failure:  # 한 장 때문에 켜 둔 서버를 버리지 않는다
            error = done["errors"][key] = f"{type(failure).__name__}: {failure}"[:500]
        else:
            seconds = round(time.perf_counter() - start, 2)
            made.save(images / f"{key}.png")
            done["errors"].pop(key, None)
            done["images"][key] = {
                "label": work["label"],
                "seconds": seconds,
                "sha256": hashlib.sha256((images / f"{key}.png").read_bytes()).hexdigest(),
            }
        done["memory_gb"] = max(model.memory(), done.get("memory_gb", 0))
        saved.write_text(json.dumps(done, ensure_ascii=False, indent=1), "utf-8")
        print(f"{number}/{len(todo)} {work['label']} {error or f'{seconds}초'}", flush=True)
        if error and not done["images"]:
            raise SystemExit("첫 장이 안 되면 나머지도 안 된다")


if __name__ == "__main__":
    main()
