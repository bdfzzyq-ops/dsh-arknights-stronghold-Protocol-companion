"""用一格参照，把上一行整行平移到上一 j 行。

参照格四点用左下原点（y 向上），写盘时自动翻成设备坐标。
"""
import argparse
import json

from map_draw_v2 import order_quad, quad_center


def to_device(pts, origin):
    out = []
    for x, y in pts:
        out.append((x, 1080 - y) if origin == "bl" else (x, y))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="已有行的 cells json")
    ap.add_argument("--ref", required=True, help="目标行的参照格四点：x,y x,y x,y x,y")
    ap.add_argument("--k", type=int, required=True, help="参照格的 k")
    ap.add_argument("--j", type=int, required=True, help="参照格的 j（要生成的行）")
    ap.add_argument("--origin", default="bl", choices=["bl", "tl"])
    ap.add_argument("--layer", default=None)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    base = json.load(open(a.base, encoding="utf-8"))
    cells = base["cells"]
    jb = cells[0]["j"]
    if a.j == jb:
        raise SystemExit("--j 与 base 行的 j 相同，无需平移")

    ref_quad = order_quad(to_device([tuple(float(v) for v in p.split(",")) for p in a.ref.split()], a.origin))
    ref_center = quad_center(ref_quad)

    src = next((c for c in cells if c["k"] == a.k), None)
    if src is None:
        raise SystemExit(f"base 行里没有 k={a.k} 的格")
    dx = ref_center[0] - src["center"][0]
    dy = ref_center[1] - src["center"][1]

    out = []
    for c in cells:
        out.append({
            "k": c["k"],
            "j": a.j,
            "nature": c.get("nature", "unknown"),
            "quad": [[p[0] + dx, p[1] + dy] for p in c["quad"]],
            "center": [c["center"][0] + dx, c["center"][1] + dy],
            "w": c["w"],
            "h": c["h"],
        })
    out.sort(key=lambda c: c["k"])

    data = {
        "map_id": a.layer or base.get("map_id"),
        "source_image": base["source_image"],
        "source_size": base.get("source_size"),
        "layer": a.layer or base.get("layer"),
        "shift": [round(dx, 1), round(dy, 1)],
        "cells": out,
    }
    json.dump(data, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(f"shift dx={dx:.1f} dy={dy:.1f}  cells={len(out)}  j={a.j}")
    for c in out:
        print(f"({c['k']},{c['j']}) center=({c['center'][0]:.0f},{c['center'][1]:.0f})")
    print(f"-> {a.out}")


if __name__ == "__main__":
    main()
