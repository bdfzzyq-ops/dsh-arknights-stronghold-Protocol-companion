"""从截图里裁一块出来，存成模板：assets/templates/<名字>.png

用法：
  python tools/crop.py shots\\now.png --box 120,880,220,90 --name battle-bottom
  python tools/crop.py shots\\now.png --box 120,880,220,90 --name battle-bottom --scale 2 --preview

- `--box x,y,w,h` 用**原图坐标**（1920x1080）。用 tools/pick.html 量。
- `--scale` 放大（小字/小图标放大两倍更好认）。
- `--preview` 顺手在 shots/ 里存一张带红框的原图，确认没裁错。
- 裁的规矩：只裁**不会变**的东西（按钮、图标、标题）。别把数字、计时、血量裁进去。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from core import vision  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--box", required=True, help="x,y,w,h（原图坐标）")
    ap.add_argument("--name", required=True, help="模板名，不要带 .png")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--preview", action="store_true")
    args = ap.parse_args(argv)

    src = Path(args.image)
    rgb = vision.load_rgb(src)
    h_img, w_img = rgb.shape[:2]
    x, y, w, h = [int(v) for v in args.box.split(",")]
    if x < 0 or y < 0 or x + w > w_img or y + h > h_img:
        raise SystemExit(f"box 超出图片范围：图 {w_img}x{h_img}，box {x},{y},{w},{h}")

    patch = rgb[y : y + h, x : x + w]
    if args.scale != 1.0:
        patch = np.array(
            Image.fromarray(patch).resize((int(w * args.scale), int(h * args.scale)), Image.LANCZOS)
        )
    dest = ROOT / "assets" / "templates" / f"{args.name}.png"
    dest.parent.mkdir(parents=True, exist_ok=True)
    vision.save_rgb(patch, dest)
    print(f"模板: {dest}  ({patch.shape[1]}x{patch.shape[0]})")

    if args.preview:
        hit = [{"x": x, "y": y, "w": w, "h": h, "score": 1.0}]
        prev = ROOT / "shots" / f"preview-{args.name}.png"
        vision.save_rgb(vision.annotate(rgb, hit, [args.name]), prev)
        print(f"预览: {prev}")


if __name__ == "__main__":
    main()
