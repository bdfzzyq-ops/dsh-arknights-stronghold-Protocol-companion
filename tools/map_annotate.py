"""地图格子标注器。

用途：遇到新地图时，用「商店已收起」的截图跑一遍，产出
  1) 带直角坐标系 + 每格编号 + 性质的标注图（给人和给模型看）
  2) 该地图的 JSON（每格中心点，可直接当 draganddrop 落点用）

坐标系约定（按用户口径）：
  x = 列号，从左往右 1,2,3...
  y = 行号，从下往上 1,2,3...
  格子中心 = (X0 + (x-1)*CW, Y0 - (y-1)*CH)
  X0/Y0 对应 (x=1, y=1) 那格的中心。

用法：
  python tools/map_annotate.py --img shots/cl1.png --out docs/maps/m02 --grid x0=172,y0=783,cw=132,ch=107
  python tools/map_annotate.py --img a.png --out out/x --input-w 2559 --input-h 1599 --grid ...
网格参数写的是「输入图坐标系」下的像素；工具会按 1920x1080 归一化后再回写成
设备坐标（device 坐标 = 归一化 * 1920/1080，方便直接给 Device.drag_dd 用）。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

NATURE_LABEL = {
    "gate_blue": "蓝门", "gate_red": "红门", "obstacle": "障碍",
    "high": "高台", "ground": "地面", "forbid": "禁", "unknown": "?",
}

NATURE_COLOR = {
    "gate_blue": (60, 170, 255),
    "gate_red": (255, 70, 70),
    "unknown": (200, 200, 200),
    "obstacle": (170, 120, 60),
    "high": (120, 200, 255),
    "ground": (120, 255, 160),
    "forbid": (120, 120, 120),
}


def parse_grid(s: str) -> dict:
    out = {}
    for part in s.split(","):
        k, v = part.split("=")
        out[k.strip()] = float(v)
    for need in ("x0", "y0", "cw", "ch"):
        if need not in out:
            raise SystemExit(f"--grid 缺少 {need}")
    return out


def font(size: int):
    for name in ("msyh.ttc", "simhei.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--img", required=True)
    ap.add_argument("--out", required=True, help="输出前缀，会生成 <out>.png 和 <out>.json")
    ap.add_argument("--grid", default="", help="x0=..,y0=..,cw=..,ch=..（输入图像素）")
    ap.add_argument("--cols", type=int, default=12)
    ap.add_argument("--rows", type=int, default=8)
    ap.add_argument("--marks", default="", help="额外标记 k,j=nature;... 例如 3,3=gate_blue;11,3=gate_red")
    ap.add_argument("--map-id", default="")
    ap.add_argument("--anchors", default="",
                    help="已知格心：k,j=px,py;... 给了就按仿射拟合（透视/斜接），忽略 --grid")
    ap.add_argument("--grid-tight", action="store_true", help="用仿射时仍画矩形框")
    args = ap.parse_args()

    anchors = []
    if args.anchors:
        for item in args.anchors.split(";"):
            if not item.strip():
                continue
            key, px = item.split("=")
            k, j = key.split(",")
            px, py = px.split(",")
            anchors.append((float(k), float(j), float(px), float(py)))
        if len(anchors) < 3:
            raise SystemExit("--anchors 至少要 3 个点")
    g = parse_grid(args.grid) if not anchors else None
    im = Image.open(args.img).convert("RGB")
    W, H = im.size

    marks = {}
    if args.marks:
        for item in args.marks.split(";"):
            if not item.strip():
                continue
            key, nat = item.split("=")
            k, j = key.split(",")
            marks[(int(k), int(j))] = nat.strip()

    sx, sy = W / 1920.0, H / 1080.0   # 换算成 1920x1080 设备坐标

    # 仿射系数：px = a0 + a1*k + a2*j ; py = b0 + b1*k + b2*j
    if anchors:
        A = np.array([[1.0, a[0], a[1]] for a in anchors])
        bx = np.array([a[2] for a in anchors])
        by = np.array([a[3] for a in anchors])
        ax_, *_ = np.linalg.lstsq(A, bx, rcond=None)
        ay_, *_ = np.linalg.lstsq(A, by, rcond=None)
        print("affine x:", [round(v, 3) for v in ax_], " y:", [round(v, 3) for v in ay_])
        for (k, j, px, py) in anchors:
            rx = ax_[0] + ax_[1] * k + ax_[2] * j
            ry = ay_[0] + ay_[1] * k + ay_[2] * j
            print(f"  anchor ({int(k)},{int(j)}) -> fit ({rx:.0f},{ry:.0f}) vs real ({px:.0f},{py:.0f})")
        def center(k, j):
            return (ax_[0] + ax_[1] * k + ax_[2] * j, ay_[0] + ay_[1] * k + ay_[2] * j)
        def corners(k, j):
            return [center(k - 0.5, j - 0.5), center(k + 0.5, j - 0.5),
                    center(k + 0.5, j + 0.5), center(k - 0.5, j + 0.5)]
    else:
        def center(k, j):
            return (g["x0"] + (k - 1) * g["cw"], g["y0"] - (j - 1) * g["ch"])
        def corners(k, j):
            cx, cy = center(k, j)
            hw, hh = g["cw"] / 2, g["ch"] / 2
            return [(cx - hw, cy - hh), (cx + hw, cy - hh), (cx + hw, cy + hh), (cx - hw, cy + hh)]

    # ---- 画 ----
    out = im.copy()
    d = ImageDraw.Draw(out, "RGBA")
    f_id = font(max(13, int(W / 130)))
    f_sm = font(max(16, int(W / 92)))
    f_ax = font(max(18, int(W / 80)))

    for k in range(1, args.cols + 1):
        for j in range(1, args.rows + 1):
            cx, cy = center(k, j)
            if not (0 <= cx < W and 0 <= cy < H):
                continue
            nat = marks.get((k, j), "unknown")
            col = NATURE_COLOR.get(nat, NATURE_COLOR["unknown"])
            quad = corners(k, j)
            d.polygon(quad, outline=(*col, 190), fill=(*col, 70) if nat != "unknown" else None)
            cx_, cy_ = cx, cy
            lab = NATURE_LABEL.get(nat, "?")
            d.text((cx_ - 22, cy_ - 8), lab, font=f_sm, fill=(255, 255, 255, 255))
            d.text((cx_ - 18, cy_ + 8), f"{k},{j}", font=f_id, fill=(*col, 255))
            d.ellipse([cx - 3, cy - 3, cx + 3, cy + 3], fill=(255, 255, 0, 220))

    # ---- 坐标轴 ----
    if anchors:
        axtop = center(1, args.rows)[1]
        ax_left = center(1, 1)[0]
        gx0, gy0, gcw, gch = center(1, 1)[0], center(1, 1)[1], ax_[1], -ay_[2]
    else:
        axtop = g["y0"] - (args.rows - 1) * g["ch"]
        ax_left = g["x0"] - g["cw"] / 2
        gx0, gy0, gcw, gch = g["x0"], g["y0"], g["cw"], g["ch"]
    bx0, by0 = center(1, 1)
    ex0, ey0 = center(args.cols, 1)
    e0x, e0y = center(1, args.rows)
    d.line([(bx0, by0), (ex0, ey0)], fill=(255, 230, 0, 255), width=3)
    d.line([(bx0, by0), (e0x, e0y)], fill=(255, 230, 0, 255), width=3)
    for k in range(1, args.cols + 1):
        x, y = center(k, 1)
        d.ellipse([x - 6, y - 6, x + 6, y + 6], fill=(255, 230, 0, 255))
        d.text((x - 8, y + 12), str(k), font=f_ax, fill=(255, 230, 0, 255))
    for j in range(1, args.rows + 1):
        x, y = center(1, j)
        d.ellipse([x - 6, y - 6, x + 6, y + 6], fill=(255, 230, 0, 255))
        d.text((x - 34, y - 12), str(j), font=f_ax, fill=(255, 230, 0, 255))
    d.text((ex0 + 10, ey0 - 12), "x", font=f_ax, fill=(255, 230, 0, 255))
    d.text((e0x - 30, e0y - 30), "y", font=f_ax, fill=(255, 230, 0, 255))

    outp = pathlib.Path(args.out)
    outp.parent.mkdir(parents=True, exist_ok=True)
    out.save(outp.with_suffix(".png"))

    # ---- 导出格子表（设备 1920x1080 坐标）----
    cells = []
    for k in range(1, args.cols + 1):
        for j in range(1, args.rows + 1):
            cx, cy = center(k, j)
            cells.append({
                "k": k, "j": j,
                "nature": marks.get((k, j), "unknown"),
                "x": round(cx / sx, 1), "y": round(cy / sy, 1),
            })
    data = {
        "map_id": args.map_id or outp.name,
        "source_image": str(args.img),
        "source_size": [W, H],
        "anchors": anchors,
        "affine": {"x": list(map(float, ax_)) if anchors else None,
                    "y": list(map(float, ay_)) if anchors else None},
        "grid_input_px": g,
        "grid_device_px": ({"x0": round(g["x0"] / sx, 1), "y0": round(g["y0"] / sy, 1),
                             "cw": round(g["cw"] / sx, 1), "ch": round(g["ch"] / sy, 1)}
                            if g else None),
        "cols": args.cols, "rows": args.rows,
        "cells": cells,
    }
    outp.with_suffix(".json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"annotated -> {outp.with_suffix('.png')}")
    print(f"cells     -> {outp.with_suffix('.json')}  ({len(cells)} 格)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
