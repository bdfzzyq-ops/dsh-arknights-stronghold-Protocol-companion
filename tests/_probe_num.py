"""临时探针：数字读不出来时，试放大/灰度/反相/关检测。"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import vision

png = sys.argv[1] if len(sys.argv) > 1 else "shots/s44.png"
img = vision._load(png)


def variants(box, scale):
    x0, y0, x1, y1 = box
    crop = img[y0:y1, x0:x1]
    im = Image.fromarray(crop)
    big = im.resize((im.width * scale, im.height * scale), Image.LANCZOS)
    yield "rgb", np.asarray(big)
    g = np.asarray(big.convert("L"))
    yield "gray", g
    yield "inv", 255 - g
    # 强对比：按分位数拉伸
    lo, hi = np.percentile(g, 5), np.percentile(g, 95)
    yield "stretch", np.clip((g - lo) * 255.0 / max(1, hi - lo), 0, 255).astype(np.uint8)


TESTS = (("round", (690, 20, 790, 62)), ("money", (1730, 745, 1900, 800)))

for name, box in TESTS:
    print(f"\n=== {name} {box}")
    for scale in (4, 8):
        for vname, arr in variants(box, scale):
            try:
                res, _ = vision._ocr()(arr)
            except Exception as e:  # noqa: BLE001
                print(f"  x{scale} {vname}: ERR {e}")
                continue
            txt = [(str(t).strip(), round(float(c), 2)) for _b, t, c in (res or [])]
            if txt:
                print(f"  x{scale} {vname}: {txt}")
