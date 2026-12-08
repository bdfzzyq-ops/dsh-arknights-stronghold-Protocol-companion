"""在放置态截图里逐格测「可放置」绿幕，输出 7x12 判定表。

用法：
    python tools/nature_probe.py --cells docs/maps/M_sand01_dev/high_j1to7.json \
        --static shots/probe0.png --probe shots/probe1.png [--thr 0.25] [--write]
"""
import argparse
import json

import numpy as np
from PIL import Image, ImageDraw


def inner_poly(quad, shrink=0.28):
    """把四边形向质心收缩，避开格线的描边与相邻格光晕。"""
    q = np.array(quad, dtype=float)
    c = q.mean(axis=0)
    return [tuple(c + (p - c) * (1 - shrink)) for p in q]


def green_ratio(img, poly):
    w, h = img.size
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).polygon(poly, fill=255)
    a = np.asarray(img, dtype=np.int16)
    m = np.asarray(mask, dtype=bool)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    green = (g > r + 8) & (r > b + 15) & (g > 120)
    tot = int(m.sum())
    if tot == 0:
        return 0.0
    return float((green & m).sum()) / tot


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cells", required=True)
    ap.add_argument("--static", required=True)
    ap.add_argument("--probe", required=True)
    ap.add_argument("--thr", type=float, default=0.25)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    data = json.load(open(args.cells, encoding="utf-8"))
    cells = data["cells"]
    st = Image.open(args.static).convert("RGB")
    pb = Image.open(args.probe).convert("RGB")
    if st.size != pb.size:
        print(f"尺寸不一致 {st.size} vs {pb.size}")
        return

    grid = {}
    for c in cells:
        poly = inner_poly(c["quad"])
        d = green_ratio(pb, poly) - green_ratio(st, poly)
        c["green_delta"] = round(d, 3)
        grid[(c["k"], c["j"])] = d
        if args.write:
            c["nature"] = "ground" if d >= args.thr else "obstacle"

    ks = sorted({k for k, _ in grid})
    js = sorted({j for _, j in grid})
    print("      " + "".join(f"{k:>6}" for k in ks))
    for j in reversed(js):
        row = "".join(
            f"{'O' if grid.get((k, j), 0) >= args.thr else '.':>6}" for k in ks
        )
        print(f"j={j:<3} {row}")
    hit = sum(1 for v in grid.values() if v >= args.thr)
    print(f"可放 {hit}/{len(cells)} 格（阈值 {args.thr}）")

    if args.write:
        json.dump(data, open(args.cells, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"已写回 {args.cells}")


if __name__ == "__main__":
    main()
