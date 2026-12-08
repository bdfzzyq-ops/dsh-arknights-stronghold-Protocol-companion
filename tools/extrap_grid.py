"""用已点格子拟合单应，外推整张格网并渲染。实测格只描边，推测格半透明高亮。"""
import argparse
import json
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, "tools")
from lattice_h import cell_quad, fit  # noqa: E402


def reorder(quad):
    """把任意顺序的四点整理成 下左 / 下右 / 上左 / 上右。"""
    pts = sorted(quad, key=lambda p: p[1])
    up, low = pts[:2], pts[2:]
    up = sorted(up, key=lambda p: p[0])
    low = sorted(low, key=lambda p: p[0])
    return [low[0], low[1], up[0], up[1]]


def center_of(quad):
    return (sum(p[0] for p in quad) / 4, sum(p[1] for p in quad) / 4)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cells", default="docs/maps/M_sand01_dev/ground_grid.json")
    ap.add_argument("--src", default="shots/cl1.png")
    ap.add_argument("--out", default="shots/ground_infer.png")
    ap.add_argument("--kmax", type=int, default=12)
    ap.add_argument("--jmax", type=int, default=7)
    ap.add_argument("--label", action="store_true", help="给推测格写编号")
    args = ap.parse_args()

    data = json.load(open(args.cells, encoding="utf-8"))
    known = [{"k": c["k"], "j": c["j"], "quad": reorder(c["quad"])}
             for c in data["cells"] if c.get("quad")]
    h, mean, mx, n = fit(known)
    print(f"fit n={n} mean={mean:.2f}px max={mx:.2f}px")
    measured = {(c["k"], c["j"]): c["quad"] for c in known}

    im = Image.open(args.src).convert("RGB")
    dr = ImageDraw.Draw(im, "RGBA")
    for j in range(1, args.jmax + 1):
        for k in range(1, args.kmax + 1):
            quad = measured.get((k, j)) or cell_quad(h, k, j)
            pts = [tuple(p) for p in quad]
            if (k, j) in measured:
                dr.polygon(pts, outline=(80, 230, 140, 255))
            else:
                dr.polygon(pts, fill=(60, 200, 255, 70), outline=(60, 220, 255, 235))
                if args.label:
                    cx, cy = center_of(quad)
                    dr.text((cx - 10, cy - 5), f"{k},{j}", fill=(255, 255, 255))
    im.save(args.out)
    print("measured", len(measured), "->", args.out)


if __name__ == "__main__":
    main()
