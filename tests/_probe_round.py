"""临时探针：回合数字的白框 + 黑字提取。"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import vision

png = sys.argv[1] if len(sys.argv) > 1 else "shots/s44.png"
img = vision._load(png)
g = np.asarray(Image.fromarray(img).convert("L"))

# 回合区：y 20~65，x 620~830
sub = g[18:66, 620:840]
print("sub shape", sub.shape, "max", sub.max())

# 白框：亮度 > 175 且成大块
box_mask = sub > 175
ys, xs = np.nonzero(box_mask)
if len(xs):
    print(f"white bbox in sub: x {xs.min()}~{xs.max()}  y {ys.min()}~{ys.max()}  px={len(xs)}")
    x0, x1 = xs.min() + 620, xs.max() + 620
    y0, y1 = ys.min() + 18, ys.max() + 18
    print(f"device bbox = ({x0},{y0},{x1},{y1})  w={x1-x0+1} h={y1-y0+1}")
    # 白框内的暗字
    inner = g[y0:y1 + 1, x0:x1 + 1]
    dark = inner < 110
    dys, dxs = np.nonzero(dark)
    if len(dxs):
        print(f"  dark px={len(dxs)}  x {dxs.min()}~{dxs.max()}  y {dys.min()}~{dys.max()}")
        dx0, dx1 = dxs.min() + x0, dxs.max() + x0
        dy0, dy1 = dys.min() + y0, dys.max() + y0
        print(f"  digit bbox = ({dx0},{dy0},{dx1},{dy1})  w={dx1-dx0+1} h={dy1-dy0+1}")
        im = Image.fromarray(img[dy0:dy1 + 1, dx0:dx1 + 1])
        im = im.resize((im.width * 8, im.height * 8), Image.NEAREST)
        im.save("shots/_digit_round.png")
        print("  saved shots/_digit_round.png")
    else:
        print("  no dark px inside white box")
else:
    print("no white box found")
