"""用放置态绿幕（可放区域填充）反解「地面层」格网。

高台层格网由手报坐标拟合；地面层屏幕位置不同，这里直接让格网去贴合绿幕填充。
    python tools/lattice_fill.py --probe shots/held.png --init <json> [--write]
"""
import argparse
import json

import cv2
import numpy as np

KMAX, JMAX = 12, 7


def green_fill(path):
    img = cv2.imread(path)
    B, G, R = img[..., 0].astype(int), img[..., 1].astype(int), img[..., 2].astype(int)
    m = ((G > R + 8) & (R > B + 15) & (G > 120)).astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    m = cv2.GaussianBlur(m, (7, 7), 0)
    return m.astype(np.float32) / 255.0


def quad(H, k, j):
    pts = []
    for u, v in ((k - 0.5, j - 0.5), (k + 0.5, j - 0.5), (k - 0.5, j + 0.5), (k + 0.5, j + 0.5)):
        p = H @ np.array([u, v, 1.0])
        pts.append((p[0] / p[2], p[1] / p[2]))
    return np.array(pts, dtype=np.float32)


def inner_points(H, k, j, n=4, shrink=0.55):
    q = quad(H, k, j)
    c = q.mean(axis=0)
    pts = [c]
    for a, b in ((0, 1), (1, 3), (3, 2), (2, 0)):
        pts.append((q[a] + q[b]) / 2 * shrink + c * (1 - shrink))
    return np.array(pts, dtype=np.float32)


def score(H, S, kmin=1, kmax=KMAX, jmin=1, jmax=JMAX):
    h, w = S.shape
    vals = []
    for k in range(kmin, kmax + 1):
        for j in range(jmin, jmax + 1):
            p = inner_points(H, k, j)
            xs = np.clip(p[:, 0].round().astype(int), 0, w - 1)
            ys = np.clip(p[:, 1].round().astype(int), 0, h - 1)
            vals.append(S[ys, xs])
    return float(np.concatenate(vals).mean())


def refine(H0, S, steps=(16, 8, 4, 2, 1)):
    H = H0.copy()
    best = score(H, S)
    for step in steps:
        improved = True
        guard = 0
        while improved and guard < 40:
            improved = False
            guard += 1
            for i in range(3):
                for j in range(3):
                    if i == 2 and j == 2:
                        continue
                    for d in (step, -step):
                        T = H.copy()
                        T[i, j] += d * (0.0004 if i == 2 else 1.0)
                        s = score(T, S)
                        if s > best + 2e-4:
                            best, H, improved = s, T, True
    return H, best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", required=True)
    ap.add_argument("--init", required=True)
    ap.add_argument("--out", default="docs/maps/M_sand01_dev/ground_j1to7.json")
    args = ap.parse_args()

    S = green_fill(args.probe)
    init = json.load(open(args.init, encoding="utf-8"))
    H0 = np.array(init["homography"], dtype=np.float64)
    print(f"初值（高台层）填充分 {score(H0, S):.4f}")

    # 地面层相对高台层先粗移半格再精修
    bestH, bestS = None, -1
    for dy in (-0.6, -0.3, 0.3, 0.6):
        T = H0.copy()
        p = T @ np.array([0, dy, 1.0])
        T[0, 2] += (p[0] / p[2]) - T[0, 2] if False else 0
        T2 = H0.copy()
        sh = H0 @ np.array([0.0, 1.0, 0.0]) - H0 @ np.array([0.0, 0.0, 1.0])
        T2[0, 2] += sh[0] * dy * 1.0
        T2[1, 2] += sh[1] * dy * 1.0
        s = score(T2, S)
        if s > bestS:
            bestS, bestH = s, T2
    print(f"半格平移初值 {bestS:.4f}")

    H, s = refine(bestH, S)
    print(f"精修填充分 {s:.4f}")

    h, w = S.shape
    per = {}
    for k in range(1, KMAX + 1):
        for j in range(1, JMAX + 1):
            p = inner_points(H, k, j)
            xs = np.clip(p[:, 0].round().astype(int), 0, w - 1)
            ys = np.clip(p[:, 1].round().astype(int), 0, h - 1)
            per[(k, j)] = float(S[ys, xs].mean())

    print("     " + "".join(f"{k:>6}" for k in range(1, KMAX + 1)))
    for j in range(JMAX, 0, -1):
        row = "".join(f"{'O' if per[(k, j)] >= 0.35 else '.':>6}" for k in range(1, KMAX + 1))
        print(f"j={j}  {row}")

    cells = []
    for k in range(1, KMAX + 1):
        for j in range(1, JMAX + 1):
            q = quad(H, k, j)
            cells.append({
                "k": k, "j": j,
                "nature": "ground" if per[(k, j)] >= 0.35 else "none",
                "quad": [[round(float(x), 1), round(float(y), 1)] for x, y in q],
                "center": [round(float(q[:, 0].mean()), 1), round(float(q[:, 1].mean()), 1)],
                "fill": round(per[(k, j)], 3),
            })
    data = {
        "map_id": "M_sand01@1K-ground",
        "source_image": "shots/held.png",
        "source_size": [1920, 1080],
        "layer": "ground",
        "homography": H.tolist(),
        "cells": cells,
    }
    json.dump(data, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"cells={len(cells)} -> {args.out}")
    print("H=", np.round(H, 5).tolist())


if __name__ == "__main__":
    main()
