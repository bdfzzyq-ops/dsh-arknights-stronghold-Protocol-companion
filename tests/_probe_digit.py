"""临时探针：资金条里切出数字（黄色连通域）。"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import vision

png = sys.argv[1] if len(sys.argv) > 1 else "shots/s44.png"
img = vision._load(png)

MONEY_BOX = (1690, 735, 1880, 810)


def yellow_mask(a: np.ndarray) -> np.ndarray:
    r, g, b = a[..., 0].astype(int), a[..., 1].astype(int), a[..., 2].astype(int)
    return (r > 170) & (g > 120) & (b < 110) & (r - b > 80)


def comps(mask: np.ndarray, min_px: int = 25):
    """4-连通分量（图小，BFS 够用）。返回 [(x0,y0,x1,y1,n)]。"""
    h, w = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    out = []
    for y in range(h):
        for x in range(w):
            if not mask[y, x] or seen[y, x]:
                continue
            stack = [(y, x)]
            seen[y, x] = True
            ys, xs = [], []
            while stack:
                cy, cx = stack.pop()
                ys.append(cy)
                xs.append(cx)
                for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    ny, nx = cy + dy, cx + dx
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
            if len(ys) >= min_px:
                out.append((min(xs), min(ys), max(xs), max(ys), len(ys)))
    return out


x0, y0, x1, y1 = MONEY_BOX
crop = img[y0:y1, x0:x1]
m = yellow_mask(crop)
print("box", MONEY_BOX, "yellow px", int(m.sum()))
for c in sorted(comps(m), key=lambda t: t[0]):
    cx0, cy0, cx1, cy1, n = c
    print(f"  bbox=({cx0},{cy0},{cx1},{cy1}) w={cx1-cx0+1} h={cy1-cy0+1} px={n}")
