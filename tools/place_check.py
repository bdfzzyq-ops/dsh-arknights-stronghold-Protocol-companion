"""在当前镜头上放一个干员：自动求镜头偏移 → 找有人的整备位 → 两段拖拽落子 → 量落点误差。

    python tools/place_check.py --k 4 --j 5 --slot auto
"""
import argparse
import json
import time

import numpy as np
from PIL import Image

from core.battle import (cell_center, ensure_shop_closed, gate_cell, load,
                         bench_slots)
from core.device import Device

GATE_REF = (536.68, 620.75)     # cl1.png（标定帧）上 blue gate 的质心


def rgb(p):
    return np.asarray(Image.open(p).convert("RGB"), dtype=np.float32)


def panel_open(p):
    a = rgb(p)
    return float(a[385:440, 165:235].mean()) < 60


def has_unit(p, cx, cy):
    a = rgb(p)
    return float(a[max(0, cy - 110):cy - 20, cx - 45:cx + 45].std()) > 60


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, required=True)
    ap.add_argument("--j", type=int, required=True)
    ap.add_argument("--layer", default="ground")
    ap.add_argument("--slot", default="auto")
    ap.add_argument("--facing", default="right")
    args = ap.parse_args()

    dev = Device()
    out = {"layer": args.layer, "k": args.k, "j": args.j}
    for _ in range(3):                      # 把界面按到静止态：关商店 + 关面板
        ensure_shop_closed(dev)
        dev.capture_png("shots/_pc0.png")
        if not panel_open("shots/_pc0.png"):
            break
        dev.tap(1750, 300)
        time.sleep(1.0)

    g = gate_cell(load("shots/_pc0.png"))
    off = (g[0] - GATE_REF[0], g[1] - GATE_REF[1])
    out["gate"] = [round(g[0], 1), round(g[1], 1)]
    out["offset"] = [round(off[0], 1), round(off[1], 1)]

    slots = bench_slots("high")
    if args.slot == "auto":
        pick = None
        for idx, _k, cx, cy in slots:
            if has_unit("shots/_pc0.png", int(cx + off[0]), int(cy + off[1])):
                pick = (idx, cx, cy)
                break
        if pick is None:
            raise SystemExit("整备区没找到干员")
    else:
        idx = int(args.slot)
        _k, _j, cx, cy = [s for s in slots if s[0] == idx][0]
        pick = (idx, cx, cy)
    out["slot"] = pick[0]

    sx, sy = int(pick[1] + off[0]), int(pick[2] + off[1] - 25)
    tx, ty = cell_center(args.layer, args.k, args.j)
    tx, ty = int(tx + off[0]), int(ty + off[1])
    out["start"], out["target"] = [sx, sy], [tx, ty]

    dev.drag_dd(sx, sy, tx, ty, 1400)
    time.sleep(0.9)
    d = {"right": (1, 0), "left": (-1, 0), "up": (0, -1), "down": (0, 1)}[args.facing]
    dev.drag_dd(tx, ty, tx + d[0] * 120, ty + d[1] * 120, 700)
    time.sleep(1.1)
    dev.capture_png("shots/_pc1.png")

    a = rgb("shots/_pc0.png").astype(np.int16)
    b = rgb("shots/_pc1.png").astype(np.int16)
    dd = np.abs(a - b).sum(axis=2)
    y0, y1 = max(0, ty - 150), min(dd.shape[0], ty + 150)
    x0, x1 = max(0, tx - 150), min(dd.shape[1], tx + 150)
    sub = dd[y0:y1, x0:x1]
    if sub.max() > 60:
        m = sub > max(60, int(sub.max() * 0.5))
        ys, xs = np.nonzero(m)
        bx, by = x0 + xs.mean(), y0 + ys.mean()
        out["landing"] = {"blob": [round(bx, 1), round(by, 1)],
                          "dx": round(bx - tx, 1), "dy": round(by - ty, 1),
                          "px": int(m.sum())}
    else:
        out["landing"] = None
    out["gate_after"] = [round(v, 1) for v in gate_cell(load("shots/_pc1.png"))]
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
