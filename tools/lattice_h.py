"""用已报格的四角拟合格网单应矩阵，再按 (k,j) 反算没报的格。

格子坐标约定：格 (k,j) 的四角在经纬坐标里是 (k±0.5, j±0.5)，
quad 顺序固定为 下左、下右、上左、上右。
"""
import argparse
import json

import numpy as np

from map_draw_v2 import quad_center

CORNERS = [(-0.5, -0.5), (0.5, -0.5), (-0.5, 0.5), (0.5, 0.5)]


def _pairs(cells):
    for c in cells:
        if len(c["quad"]) != 4:
            continue
        for (du, dv), (x, y) in zip(CORNERS, c["quad"]):
            yield float(c["k"]) + du, float(c["j"]) + dv, float(x), float(y)


def fit(cells):
    A, b = [], []
    for u, v, x, y in _pairs(cells):
        A.append([u, v, 1, 0, 0, 0, -x * u, -x * v])
        b.append(x)
        A.append([0, 0, 0, u, v, 1, -y * u, -y * v])
        b.append(y)
    sol, *_ = np.linalg.lstsq(np.array(A, float), np.array(b, float), rcond=None)
    h = np.append(sol, 1.0).reshape(3, 3)

    res = []
    for u, v, x, y in _pairs(cells):
        w = h @ np.array([u, v, 1.0])
        res.append(abs(w[0] / w[2] - x) + abs(w[1] / w[2] - y))
    return h, float(np.mean(res)), float(np.max(res)), len(res)


def project(h, u, v):
    w = h @ np.array([u, v, 1.0])
    return w[0] / w[2], w[1] / w[2]


def cell_quad(h, k, j):
    return [[round(a, 1), round(b, 1)] for a, b in
            (project(h, k + du, j + dv) for du, dv in CORNERS)]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--known", required=True)
    ap.add_argument("--evalj", type=float, required=True)
    ap.add_argument("--kmin", type=int, default=1)
    ap.add_argument("--kmax", type=int, default=8)
    ap.add_argument("--nature", default="unknown")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    data = json.load(open(a.known, encoding="utf-8"))
    h, mean, mx, n = fit(data["cells"])

    out = []
    for k in range(a.kmin, a.kmax + 1):
        quad = cell_quad(h, k, a.evalj)
        cx, cy = quad_center(quad)
        out.append({
            "k": k,
            "j": a.evalj,
            "nature": a.nature,
            "quad": quad,
            "center": [round(cx, 1), round(cy, 1)],
            "w": round(quad[1][0] - quad[0][0], 1),
            "h": round(quad[0][1] - quad[2][1], 1),
        })

    res = {
        "map_id": data.get("map_id"),
        "source_image": data.get("source_image"),
        "source_size": data.get("source_size"),
        "layer": data.get("layer"),
        "homography": h.tolist(),
        "fit": {"mean": mean, "max": mx, "n": n},
        "cells": out,
    }
    json.dump(res, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print(f"fit n={n} mean={mean:.2f}px max={mx:.2f}px")
    for c in out:
        print(f"({c['k']},{c['j']:g}) w={c['w']:5.1f} h={c['h']:5.1f} "
              f"x=[{c['quad'][0][0]:.0f},{c['quad'][1][0]:.0f}] "
              f"center=({c['center'][0]:.0f},{c['center'][1]:.0f})")
    print(f"-> {a.out}")


if __name__ == "__main__":
    main()
