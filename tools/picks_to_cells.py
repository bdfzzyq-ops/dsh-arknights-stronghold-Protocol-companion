"""把 pick4.py 点出来的 jsonl 转成可渲染的 cells.json。

    python tools/picks_to_cells.py docs/maps/M_sand01_dev/picks_ground.jsonl \
        --src shots/grid10_clean.png --out docs/maps/M_sand01_dev/ground_grid.json
"""
import argparse
import json
import os


def order_quad(pts):
    """按重心极角排序，保证四边形不自交。"""
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    import math
    return sorted(pts, key=lambda p: math.atan2(p[1] - cy, p[0] - cx))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("jsonl")
    ap.add_argument("--src", default="shots/grid10_clean.png")
    ap.add_argument("--out", required=True)
    ap.add_argument("--map-id", default="")
    args = ap.parse_args()

    cells = []
    with open(args.jsonl, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            it = json.loads(line)
            pts = it["pts"]
            if len(pts) == 4:
                quad = order_quad(pts)
                cx = sum(p[0] for p in quad) / 4
                cy = sum(p[1] for p in quad) / 4
            else:
                quad = pts
                cx = sum(p[0] for p in pts) / len(pts)
                cy = sum(p[1] for p in pts) / len(pts)
            cells.append({
                "k": it["k"], "j": it["j"], "nature": it.get("nature", "unknown"),
                "quad": [[round(x, 1), round(y, 1)] for x, y in quad],
                "center": [round(cx, 1), round(cy, 1)],
            })

    layer = cells[0].get("layer") if cells else None
    data = {
        "map_id": args.map_id or f"M_sand01@1K-picked",
        "source_image": args.src,
        "source_size": [1920, 1080],
        "layer": next((json.loads(l)["layer"] for l in open(args.jsonl, encoding="utf-8")
                       if l.strip() and "layer" in json.loads(l)), None),
        "cells": cells,
    }
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    json.dump(data, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{len(cells)} 格 -> {args.out}")


if __name__ == "__main__":
    main()
