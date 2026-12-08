"""按实测格拟合单应，生成指定范围的整层格网（全部用推算值）。

    python tools/final_grid.py --cells docs/maps/M_sand01_dev/ground_grid.json \
        --kmin 3 --kmax 11 --jmin 3 --jmax 6 \
        --out docs/maps/M_sand01_dev/ground_cells.json --layer ground
"""
import argparse
import json
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, "tools")
from lattice_h import cell_quad, fit  # noqa: E402

FILL = {
    "ground": (90, 220, 150, 60),
    "high": (90, 190, 255, 60),
    "obstacle": (255, 180, 70, 70),
    "gate_red": (255, 90, 90, 90),
    "gate_blue": (60, 220, 255, 90),
    "none": (150, 150, 160, 90),
    "unknown": (200, 200, 210, 40),
}
EDGE = {
    "gate_red": (255, 120, 120, 255),
    "gate_blue": (90, 235, 255, 255),
    "none": (170, 170, 180, 255),
}


def reorder(quad):
    pts = sorted(quad, key=lambda p: p[1])
    up, low = pts[:2], pts[2:]
    up = sorted(up, key=lambda p: p[0])
    low = sorted(low, key=lambda p: p[0])
    return [low[0], low[1], up[0], up[1]]


def center_of(quad):
    return [round(sum(p[0] for p in quad) / 4, 1),
            round(sum(p[1] for p in quad) / 4, 1)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cells", default="docs/maps/M_sand01_dev/ground_grid.json")
    ap.add_argument("--src", default="shots/cl1.png")
    ap.add_argument("--out", default="docs/maps/M_sand01_dev/ground_cells.json")
    ap.add_argument("--png", default="shots/ground_final.png")
    ap.add_argument("--layer", default="ground")
    ap.add_argument("--kmin", type=int, default=3)
    ap.add_argument("--kmax", type=int, default=11)
    ap.add_argument("--jmin", type=int, default=3)
    ap.add_argument("--jmax", type=int, default=6)
    args = ap.parse_args()

    data = json.load(open(args.cells, encoding="utf-8"))
    known = [{"k": c["k"], "j": c["j"], "quad": reorder(c["quad"])}
             for c in data["cells"] if c.get("quad")]
    nature = {(c["k"], c["j"]): c.get("nature", "unknown") for c in data["cells"]}
    h, mean, mx, n = fit(known)
    print(f"fit n={n} mean={mean:.2f}px max={mx:.2f}px  src={args.cells}")

    cells = []
    for j in range(args.jmin, args.jmax + 1):
        for k in range(args.kmin, args.kmax + 1):
            quad = [[round(x, 1), round(y, 1)] for x, y in cell_quad(h, k, j)]
            cells.append({"k": k, "j": j,
                          "nature": nature.get((k, j), "unknown"),
                          "quad": quad, "center": center_of(quad)})
    doc = {"map_id": "M_sand01@1K-ground", "layer": args.layer,
           "source_image": args.src, "source_size": [1920, 1080],
           "homography": h.tolist() if hasattr(h, "tolist") else h, "fit": {"n": n, "mean": round(mean, 2),
                                    "max": round(mx, 2)},
           "range": {"kmin": args.kmin, "kmax": args.kmax,
                     "jmin": args.jmin, "jmax": args.jmax},
           "cells": cells}
    json.dump(doc, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{len(cells)} cells -> {args.out}")

    im = Image.open(args.src).convert("RGB")
    dr = ImageDraw.Draw(im, "RGBA")
    for c in cells:
        nat = c["nature"]
        dr.polygon([tuple(p) for p in c["quad"]],
                   fill=FILL.get(nat, FILL["unknown"]),
                   outline=EDGE.get(nat, (210, 210, 220, 220)))
        cx, cy = c["center"]
        dr.text((cx - 12, cy - 5), f"{c['k']},{c['j']}", fill=(255, 255, 255))
    im.save(args.png)
    print("png ->", args.png)


if __name__ == "__main__":
    main()
