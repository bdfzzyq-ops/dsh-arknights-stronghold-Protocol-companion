"""扫格子认人：点每格中心，面板打开就说明有干员，并把名字条裁出来。

用法：python tools/who_scan.py --k 8-11 --j 3-5
      → 打印占用格 + 名字条图片路径（每张只有 286x75 放大版，很小）
"""
import argparse
import time
from pathlib import Path

import numpy as np
from PIL import Image

from core.device import Device
from core.battle import cell_pt, settle

NAME_BOX = (14, 255, 300, 330)      # 左侧面板里名字那条


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", default="1-12")
    ap.add_argument("--j", default="3-6")
    ap.add_argument("--layer", default="ground")
    ap.add_argument("--out", default="shots/who")
    a = ap.parse_args()

    def rng(s):
        if "-" in s:
            lo, hi = s.split("-")
            return list(range(int(lo), int(hi) + 1))
        return [int(s)]

    Path(a.out).mkdir(parents=True, exist_ok=True)
    d = Device()
    png, st = settle(d)
    print("offset", st["dx"], st["dy"])
    for j in rng(a.j):
        for k in rng(a.k):
            x, y = cell_pt(png, a.layer, k, j)
            d.tap(x, y)
            time.sleep(0.55)
            shot = f"{a.out}/tap-{k}-{j}.png"
            d.capture_png(shot)
            g = np.asarray(Image.open(shot).convert("RGB"), dtype=np.int16)
            bright = float(g[385:440, 165:235].mean())
            if bright >= 60:            # 面板没开 = 这格没人
                continue
            im = Image.open(shot).convert("RGB").crop(NAME_BOX)
            im.resize((im.width * 2, im.height * 2), Image.LANCZOS).save(
                f"{a.out}/name-{k}-{j}.png")
            print(f"({k},{j}) 有人 → {a.out}/name-{k}-{j}.png")
            d.tap(1700, 300)            # 关面板
            time.sleep(0.35)


if __name__ == "__main__":
    main()
