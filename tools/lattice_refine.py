"""用图像梯度把格网参数(原点、u、v)收敛到真实格缝：纯 numpy，坐标下降。

目标函数：所有格线采样点的梯度幅值均值（格缝处最大）。
用法:
  python tools/lattice_refine.py --src shots/desel.png --origin 115,100 ^
      --u 144,0 --v 40,140 --cols 13 --rows 8 --box 120,300,1780,1000
坐标用左下角原点、y 向上。
"""
import argparse
import json

import numpy as np
from PIL import Image

W, H = 1920, 1080


def grad_mag(img):
    g = np.asarray(img.convert("L"), dtype=np.float32)
    g = np.asarray(Image.fromarray(g.astype(np.uint8)).filter(__import__("PIL.ImageFilter", fromlist=["ImageFilter"]).GaussianBlur(1)), dtype=np.float32)
    gx = np.zeros_like(g)
    gy = np.zeros_like(g)
    gx[:, 1:-1] = g[:, 2:] - g[:, :-2]
    gy[1:-1, :] = g[2:, :] - g[:-2, :]
    return np.hypot(gx, gy)


def lines_of(params, cols, rows):
    """返回每条格线（共享边）的端点列表，bl 坐标。"""
    ox, oy, ux, uy, vx, vy = params
    segs = []
    for j in range(rows + 1):
        p0 = (ox + 0 * ux + j * vy, oy + 0 * uy + j * vy)
        p1 = (ox + cols * ux + j * vy, oy + cols * uy + j * vy)
        segs.append((p0, p1))
    for k in range(cols + 1):
        p0 = (ox + k * ux + 0 * vy, oy + k * uy + 0 * vy)
        p1 = (ox + k * ux + rows * vy, oy + k * uy + rows * vy)
        segs.append((p0, p1))
    return segs


def score(params, cols, rows, gm, box, step=3.0):
    x0, y0, x1, y1 = box
    tot, cnt = 0.0, 0
    for (ax, ay), (bx, by) in lines_of(params, cols, rows):
        # bl -> device
        p0 = np.array([ax, H - ay], dtype=np.float32)
        p1 = np.array([bx, H - by], dtype=np.float32)
        n = max(2, int(np.hypot(*(p1 - p0)) / step))
        for t in np.linspace(0, 1, n):
            x, y = p0 + (p1 - p0) * t
            if x < x0 or x >= x1 or y < y0 or y >= y1:
                continue
            xi, yi = int(round(x)), int(round(y))
            tot += gm[yi, xi]
            cnt += 1
    return tot / max(cnt, 1), cnt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="shots/desel.png")
    ap.add_argument("--origin", default="115,100")
    ap.add_argument("--u", default="144,0")
    ap.add_argument("--v", default="40,140")
    ap.add_argument("--cols", type=int, default=13)
    ap.add_argument("--rows", type=int, default=8)
    ap.add_argument("--box", default="120,300,1790,1010")
    ap.add_argument("--steps", default="8,4,2,1,0.5")
    ap.add_argument("--out", default="tmp_lattice_params.json")
    args = ap.parse_args()

    def pair(s):
        a, b = s.split(",")
        return (float(a), float(b))

    o, u, v = pair(args.origin), pair(args.u), pair(args.v)
    params = [o[0], o[1], u[0], u[1], v[0], v[1]]
    gm = grad_mag(Image.open(args.src))
    box = tuple(float(x) for x in args.box.split(","))

    best, n = score(params, args.cols, args.rows, gm, box)
    print(f"init  score={best:.3f} n={n} params={params}")
    for s in [float(x) for x in args.steps.split(",")]:
        improved = True
        while improved:
            improved = False
            for i in range(6):
                for sign in (1, -1):
                    cand = params.copy()
                    cand[i] += sign * s
                    sc, _n = score(cand, args.cols, args.rows, gm, box)
                    if sc > best + 1e-6:
                        best, params = sc, cand
                        improved = True
    print(f"final score={best:.3f} params=[{', '.join(f'{p:.2f}' for p in params)}]")
    best = float(best)
    out = {"src": args.src, "cols": args.cols, "rows": args.rows, "box": box,
           "score": best,
           "origin_bl": [params[0], params[1]],
           "u": [params[2], params[3]],
           "v": [params[4], params[5]]}
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"-> {args.out}")


if __name__ == "__main__":
    main()
