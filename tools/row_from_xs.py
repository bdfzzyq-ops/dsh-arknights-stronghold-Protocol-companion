"""只报 x：一行一格写「k 右上x 右下x」，y 用固定值，自动接上一格的右边拼成一条。

用法:
  python tools/row_from_xs.py row.txt --src shots/grid10.png --out tmp_row.json ^
      --j 1 --k0 1 --left 115,100 155,240 --yb 100 --yt 240
  再 python tools/map_draw_v2.py tmp_row.json -o shots/row.png

row.txt 每行：k 右上x 右下x   （从 --k0 的下一个格开始也行，按 k 递增自动链）
"""
import argparse
import json
import re

W, H = 1920, 1080


def parse_rows(path):
    """每行 `k 右上x 右下x`；只给两个数字时自动接在上一格后面。"""
    out = []
    last = None
    for ln in open(path, encoding="utf-8"):
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        nums = re.findall(r"-?\d+\.?\d*", ln)
        if len(nums) == 2:
            k = (last + 1) if last is not None else 2
            out.append((k, float(nums[0]), float(nums[1])))
            last = k
        elif len(nums) >= 3:
            k = int(float(nums[0]))
            out.append((k, float(nums[1]), float(nums[2])))
            last = k
    out.sort(key=lambda t: t[0])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rows")
    ap.add_argument("--src", default="shots/grid10.png")
    ap.add_argument("--out", default="tmp_row.json")
    ap.add_argument("--j", type=int, default=1)
    ap.add_argument("--k0", type=int, default=1)
    ap.add_argument("--left", default="115,100 155,240", help="k0 的左下 左上（左下原点）")
    ap.add_argument("--yb", type=float, default=100.0)
    ap.add_argument("--yt", type=float, default=240.0)
    ap.add_argument("--nature", default="unknown")
    ap.add_argument("--layer", default="high", help="high 高台层 / ground 地面层，两层各一套坐标")
    ap.add_argument("--map-id", default="M_sand01@1K")
    args = ap.parse_args()

    m = re.findall(r"-?\d+\.?\d*", args.left)
    lb0, lt0 = (float(m[0]), float(m[1])), (float(m[2]), float(m[3]))
    rows = parse_rows(args.rows)

    cells = []
    lb, lt = lb0, lt0                     # 当前格左边上下两点，初始为 k0 的左边
    k = args.k0
    # k0 自己的右边由第一条记录给出
    for kk, xt, xb in rows:
        while k < kk:
            k += 1
        rb = (xb, args.yb)
        rt = (xt, args.yt)
        quad_bl = [lb, rb, lt, rt]        # 下左 下右 上左 上右
        quad = [[round(x, 1), round(H - y, 1)] for x, y in quad_bl]
        cx = sum(p[0] for p in quad) / 4
        cy = sum(p[1] for p in quad) / 4
        w = abs(rb[0] - lb[0])
        h = abs(args.yt - args.yb)
        cells.append({"k": kk, "j": args.j, "layer": args.layer,
                      "nature": args.nature, "quad": quad,
                      "center": [round(cx, 1), round(cy, 1)], "w": round(w, 1), "h": round(h, 1)})
        lb, lt = rb, rt                   # 下一格接这一格的右边
    doc = {"map_id": args.map_id, "layer": args.layer, "source_image": args.src,
           "source_size": [W, H], "cells": cells}
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    for c in cells:
        print(f"({c['k']},{c['j']}) 下边宽 {c['w']:.0f}  设备格心 {tuple(round(v) for v in c['center'])}")
    print(f"-> {args.out}  cells={len(cells)}")


if __name__ == "__main__":
    main()
