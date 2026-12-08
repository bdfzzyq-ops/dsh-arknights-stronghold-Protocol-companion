"""核对「我以为的布局」和「实际布局」是否一致（像素判据，不点屏幕）。

用法：
    python tools/check_layout.py "4,6=烈夏;5,6=折桠;6,6=摆渡人;7,6=镜匠;5,5=乌啾;5,4=折桠"

判据：格心 90x90 区域里亮度 <90 的像素数，>1500 视为有干员
（实测：有干员 2683~3436，空格 69~432）。
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, r"D:\卫戍协议伴侣")
from core.battle import cell_center, settle  # noqa: E402
from core.device import Device  # noqa: E402

DARK = 90
MIN_PX = 1500
HALF = 45
K_RANGE = range(3, 12)
J_RANGE = range(3, 7)


def parse_expected(spec):
    out = {}
    for item in spec.split(";"):
        item = item.strip()
        if not item:
            continue
        pos, name = item.split("=")
        k, j = (int(v) for v in pos.split(","))
        out[(k, j)] = name
    return out


SCENERY = {(6, 4), (7, 4), (7, 5)}   # 沙地图自带的金属脚手架，空着也会黑一片


def occupancy(png, layer="ground"):
    lum = np.asarray(Image.open(png).convert("RGB"), dtype=np.int16).mean(axis=2)
    hit = {}
    for j in J_RANGE:
        for k in K_RANGE:
            x, y = (int(v) for v in cell_center(layer, k, j))
            box = lum[y - HALF:y + HALF, x - HALF:x + HALF]
            n = int((box < DARK).sum())
            if n >= MIN_PX and (k, j) not in SCENERY:
                hit[(k, j)] = n
    return hit


def check(dev, expected, layer="ground", out="shots/check"):
    png, st = settle(dev)
    hit = occupancy(png, layer)
    missing = {c: n for c, n in expected.items() if c not in hit}
    unexpected = {c: v for c, v in hit.items() if c not in expected}
    return {"occupied": sorted(hit), "dark": hit,
            "missing": missing, "unexpected": unexpected, "png": png}


def main():
    expected = parse_expected(sys.argv[1] if len(sys.argv) > 1 else "")
    res = check(Device(), expected)
    print("实际占位:", res["occupied"])
    print("缺失:", res["missing"])
    print("多出:", res["unexpected"])
    print("一致" if not res["missing"] and not res["unexpected"] else "不一致")


if __name__ == "__main__":
    main()
