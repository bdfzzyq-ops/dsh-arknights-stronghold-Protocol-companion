"""按人工报点重画棋盘（每格四顶点，透视自动贴合）。

输入 JSON（docs/maps/<map>/cells.json）：
{
  "map_id": "M_sand01",
  "source_image": "shots/desel.png",
  "cells": [
    {"k": 3, "j": 3, "nature": "ground", "quad": [[470,505],[545,540],[620,510],[545,470]]},
    {"k": 4, "j": 3, "nature": "high",   "quad": []}          # quad 空 = 还没报点
  ]
}

输出：
  <out>.png   每格描边 + 半透明填充 + 中心十字 + "k,j 性质"
  <out>.json  每格 {k,j,nature,quad,center,w,h}，另外全局拟合一份 homography（供脚本反查/正查）

用法：
  python tools/map_draw_v2.py docs/maps/M_sand01_dev/cells.json -o docs/maps/M_sand01_dev/v2.png
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

NATURE_STYLE = {
    "ground": ("#5cd6a4", "地面"),
    "high": ("#5cc8ff", "高台"),
    "obstacle": ("#ffb347", "障碍"),
    "gate_blue": ("#38e1ff", "蓝门"),
    "gate_red": ("#ff5c5c", "红门"),
    "forbid": ("#8b93a7", "禁"),
}


def _font(size: int):
    for name in ("msyh.ttc", "simhei.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def order_quad(pts):
    """把任意顺序的四个点整理成 上/右/下/左（屏幕系，顺时针）。"""
    pts = [(float(x), float(y)) for x, y in pts]
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    ang = sorted(pts, key=lambda p: math.atan2(p[1] - cy, p[0] - cx))
    # atan2 从 -pi 起算：先上、再右、再下、再左
    return ang


def quad_center(quad):
    xs = [p[0] for p in quad]
    ys = [p[1] for p in quad]
    return sum(xs) / len(xs), sum(ys) / len(ys)


def fit_homography(cells):
    """用所有已报点格的中心 + 整数 (k,j) 最小二乘拟合 3x3 单应矩阵。

    只有一行时不拟合：j 全相同会让方程退化成病态，残差会假性爆表。
    """
    pairs = [(c["k"], c["j"], *quad_center(c["quad"])) for c in cells if len(c["quad"]) == 4]
    if len(pairs) < 4 or len({j for _k, j, _x, _y in pairs}) < 2:
        return None
    A, b = [], []
    for k, j, x, y in pairs:
        A.append([k, j, 1, 0, 0, 0, -x * k, -x * j])
        b.append(x)
        A.append([0, 0, 0, k, j, 1, -y * k, -y * j])
        b.append(y)
    sol, *_ = np.linalg.lstsq(np.array(A, float), np.array(b, float), rcond=None)
    h = np.array([sol[0], sol[1], sol[2], sol[3], sol[4], sol[5], sol[6], sol[7], 1.0])
    h = h.reshape(3, 3)
    # 残差
    res = []
    for k, j, x, y in pairs:
        v = h @ np.array([k, j, 1.0])
        px, py = v[0] / v[2], v[1] / v[2]
        res.append(math.hypot(px - x, py - y))
    return h.tolist(), float(np.mean(res)), float(np.max(res)), len(pairs)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cells_json")
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--no-fill", action="store_true")
    args = ap.parse_args(argv)

    src = Path(args.cells_json)
    data = json.loads(src.read_text(encoding="utf-8"))
    img_path = Path(data["source_image"])
    if not img_path.is_absolute():
        img_path = Path.cwd() / img_path
    base = Image.open(img_path).convert("RGB")
    W, H = base.size
    over = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    f_lab = _font(17)
    f_small = _font(13)

    cells = data["cells"]
    for c in cells:
        quad = c.get("quad") or []
        if len(quad) != 4:
            continue
        quad = order_quad(quad)
        c["quad"] = [list(map(float, p)) for p in quad]
        col, label = NATURE_STYLE.get(c.get("nature", "forbid"), ("#ffffff", c.get("nature", "")))
        rgb = tuple(int(col[i:i + 2], 16) for i in (1, 3, 5))
        if not args.no_fill:
            d.polygon([tuple(p) for p in quad], fill=rgb + (70,))
        d.line([tuple(p) for p in quad] + [tuple(quad[0])], fill=rgb + (255,), width=2)
        cx, cy = quad_center(quad)
        c["center"] = [round(cx, 1), round(cy, 1)]
        w = math.dist(quad[3], quad[1])
        h = math.dist(quad[0], quad[2])
        c["w"], c["h"] = round(w, 1), round(h, 1)
        d.line([(cx - 5, cy), (cx + 5, cy)], fill=(255, 255, 255, 235), width=1)
        d.line([(cx, cy - 5), (cx, cy + 5)], fill=(255, 255, 255, 235), width=1)
        tag = f"{c['k']:g},{c['j']:g} {label}"
        tw = d.textlength(tag, font=f_lab)
        d.rectangle([cx - tw / 2 - 3, cy - 10, cx + tw / 2 + 3, cy + 9], fill=(0, 0, 0, 175))
        d.text((cx - tw / 2, cy - 9), tag, font=f_lab, fill=rgb + (255,))

    out = Path(args.out) if args.out else src.with_suffix(".png")
    merged = Image.alpha_composite(base.convert("RGBA"), over).convert("RGB")
    dm = ImageDraw.Draw(merged)
    fit = fit_homography(cells)
    if fit:
        h, mean_res, max_res, n = fit
        dm.text((14, H - 26), f"homography fit: {n} cells, mean {mean_res:.1f}px, max {max_res:.1f}px",
                font=f_small, fill=(255, 255, 0))
    merged.save(out)

    data["homography"] = fit[0] if fit else None
    data["fit_error"] = {"mean": fit[1], "max": fit[2], "n": fit[3]} if fit else None
    outj = out.with_suffix(".json")
    outj.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{out}  cells={len([c for c in cells if len(c.get('quad') or []) == 4])}/{len(cells)}")
    if fit:
        print(f"fit: n={fit[3]} mean={fit[1]:.2f}px max={fit[2]:.2f}px")
    print(outj)


if __name__ == "__main__":
    main()
