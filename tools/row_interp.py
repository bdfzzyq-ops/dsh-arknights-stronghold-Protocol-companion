"""用一行两端的实测边界，按 j=1 行的透视比例内插出整行格边界。

给的是这一行的最左、最右边界 x（下边一组、上边一组，左下原点 y），
中间每一格的位置沿用上一行实测出的非均匀比例，不复制上一行的宽度。
"""
import argparse
import json

from map_draw_v2 import quad_center


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="上一行的 cells json（提供透视比例）")
    ap.add_argument("--j", type=int, required=True, help="要生成的行号")
    ap.add_argument("--bottom", required=True, help="下边最左x,最右x")
    ap.add_argument("--top", required=True, help="上边最左x,最右x")
    ap.add_argument("--yb", type=float, required=True, help="下边 y（左下原点）")
    ap.add_argument("--yt", type=float, required=True, help="上边 y（左下原点）")
    ap.add_argument("--layer", default=None)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    base = json.load(open(a.base, encoding="utf-8"))
    cells = sorted(base["cells"], key=lambda c: c["k"])
    k0 = cells[0]["k"]

    # 上一行的 9 条边界 x（下边 / 上边）
    b_low = [c["quad"][0][0] for c in cells]
    b_high = [c["quad"][3][0] for c in cells]
    b_low.append(cells[-1]["quad"][1][0])
    b_high.append(cells[-1]["quad"][2][0])

    def fracs(seq):
        return [(v - seq[0]) / (seq[-1] - seq[0]) for v in seq]

    f_low, f_high = fracs(b_low), fracs(b_high)

    lb, rb = (float(v) for v in a.bottom.split(","))
    lt, rt = (float(v) for v in a.top.split(","))
    yb, yt = 1080 - a.yb, 1080 - a.yt  # 转设备坐标

    xs_low = [lb + f * (rb - lb) for f in f_low]
    xs_high = [lt + f * (rt - lt) for f in f_high]

    out = []
    for i, c in enumerate(cells):
        quad = [
            [round(xs_low[i], 1), yb],
            [round(xs_low[i + 1], 1), yb],
            [round(xs_high[i], 1), yt],
            [round(xs_high[i + 1], 1), yt],
        ]
        cx, cy = quad_center(quad)
        out.append({
            "k": k0 + i,
            "j": a.j,
            "nature": c.get("nature", "unknown"),
            "quad": quad,
            "center": [round(cx, 1), round(cy, 1)],
            "w": round(xs_low[i + 1] - xs_low[i], 1),
            "h": round(a.yt - a.yb, 1),
        })

    data = {
        "map_id": a.layer or base.get("map_id"),
        "source_image": base["source_image"],
        "source_size": base.get("source_size"),
        "layer": a.layer or base.get("layer"),
        "cells": out,
    }
    json.dump(data, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(f"j={a.j}  cells={len(out)}  bottom {lb}->{rb}  top {lt}->{rt}")
    for c in out:
        print(f"({c['k']},{c['j']}) w={c['w']:5.1f}  x=[{c['quad'][0][0]:.0f},{c['quad'][1][0]:.0f}]  center=({c['center'][0]:.0f},{c['center'][1]:.0f})")
    print(f"-> {a.out}")


if __name__ == "__main__":
    main()
