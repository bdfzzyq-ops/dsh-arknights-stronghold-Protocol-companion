"""按一个锚点格 + 两个边向量外推整张格网，只画线不填色，用来核边缝。

用法:
  python tools/lattice_fit.py --origin 115,100 --u 144,0 --v 40,140 ^
      --cols 14 --rows 9 --out shots/lattice.png
坐标一律用左下角原点、y 向上；写盘时自动翻成设备坐标。
"""
import argparse
import json
import os

from PIL import Image, ImageDraw

W, H = 1920, 1080


def bl_to_dev(p):
    return (p[0], H - p[1])


def cell_quad(origin, u, v, k, j):
    """k 向右、j 向上，返回左上角原点的设备坐标四角（顺序：下左 下右 上右 上左）。"""
    ox, oy = origin
    ux, uy = u
    vx, vy = v
    bl = [
        (ox + k * ux + j * vx, oy + k * uy + j * vy),
        (ox + (k + 1) * ux + j * vx, oy + (k + 1) * uy + j * vy),
        (ox + (k + 1) * ux + (j + 1) * vx, oy + (k + 1) * uy + (j + 1) * vy),
        (ox + k * ux + (j + 1) * vx, oy + k * uy + (j + 1) * vy),
    ]
    return [bl_to_dev(p) for p in bl]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="shots/desel.png")
    ap.add_argument("--out", default="shots/lattice.png")
    ap.add_argument("--origin", default="115,100")
    ap.add_argument("--u", default="144,0")
    ap.add_argument("--v", default="40,140")
    ap.add_argument("--cols", type=int, default=14)
    ap.add_argument("--rows", type=int, default=9)
    ap.add_argument("--k0", type=int, default=0)
    ap.add_argument("--j0", type=int, default=0)
    ap.add_argument("--label", action="store_true", help="每格写 k,j")
    ap.add_argument("--line-alpha", type=int, default=160)
    ap.add_argument("--thick", type=int, default=2)
    ap.add_argument("--out-json", default="")
    args = ap.parse_args()

    def pair(s):
        a, b = s.split(",")
        return (float(a), float(b))

    origin, u, v = pair(args.origin), pair(args.u), pair(args.v)
    img = Image.open(args.src).convert("RGB")
    if img.size != (W, H):
        img = img.resize((W, H), Image.LANCZOS)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    col = (255, 0, 255, args.line_alpha)
    cells = []
    for j in range(args.j0, args.j0 + args.rows):
        for k in range(args.k0, args.k0 + args.cols):
            q = cell_quad(origin, u, v, k, j)
            d.line(q + [q[0]], fill=col, width=args.thick)
            cx = sum(p[0] for p in q) / 4
            cy = sum(p[1] for p in q) / 4
            cells.append({"k": k, "j": j, "center": [round(cx, 1), round(cy, 1)],
                          "quad": [[round(x, 1), round(y, 1)] for x, y in q]})
            if args.label:
                d.text((cx - 12, cy - 6), f"{k},{j}", fill=(255, 255, 0, 255))
    img = Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")
    img.save(args.out)
    if args.out_json:
        meta = {"source_image": args.src, "origin_bl": origin, "u": u, "v": v,
                "cols": args.cols, "rows": args.rows, "cells": cells}
        with open(args.out_json, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
    print(f"{args.out}  cells={len(cells)}  u={u} v={v}")


if __name__ == "__main__":
    main()
