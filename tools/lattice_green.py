"""用放置态绿幕边缘精修格网，并按边缘响应判定每格是否可放置。

    python tools/lattice_green.py --cells <json> --probe shots/held.png [--write]

输出：精修后的单应矩阵、每格 seam 分、点位判定表。
"""
import argparse
import json

import cv2
import numpy as np

KMAX, JMAX = 12, 7


def seam_image(path):
    img = cv2.imread(path)
    B, G, R = img[..., 0].astype(int), img[..., 1].astype(int), img[..., 2].astype(int)
    m = ((G > R + 8) & (R > B + 15) & (G > 120)).astype(np.uint8) * 255
    m = cv2.dilate(m, np.ones((5, 5), np.uint8))
    m = cv2.GaussianBlur(m, (9, 9), 0)
    return m.astype(np.float32) / 255.0, m.shape


def cell_quad(H, k, j):
    """格角点屏幕坐标，顺序 下左/下右/上左/上右。"""
    pts = []
    for u, v in ((k - 0.5, j - 0.5), (k + 0.5, j - 0.5), (k - 0.5, j + 0.5), (k + 0.5, j + 0.5)):
        p = H @ np.array([u, v, 1.0])
        pts.append((p[0] / p[2], p[1] / p[2]))
    return np.array(pts, dtype=np.float32)


def edges_of(quad, n=9):
    a = np.vstack([quad[0], quad[2]])   # 左边
    b = np.vstack([quad[1], quad[3]])   # 右边
    c = np.vstack([quad[0], quad[1]])   # 下边
    d = np.vstack([quad[2], quad[3]])   # 上边
    out = []
    for seg in (a, b, c, d):
        for t in np.linspace(0.15, 0.85, n):
            out.append(seg[0] + (seg[1] - seg[0]) * t)
    return np.array(out, dtype=np.float32)


def score(H, S, kmin=1, kmax=KMAX, jmin=1, jmax=JMAX):
    h, w = S.shape
    vals = []
    for k in range(kmin, kmax + 1):
        for j in range(jmin, jmax + 1):
            pts = edges_of(cell_quad(H, k, j))
            xs = np.clip(pts[:, 0].round().astype(int), 0, w - 1)
            ys = np.clip(pts[:, 1].round().astype(int), 0, h - 1)
            vals.append(S[ys, xs])
    return float(np.concatenate(vals).mean())


def refine(H0, S, steps=(8, 4, 2, 1)):
    H = H0.copy()
    best = score(H, S)
    for step in steps:
        improved = True
        while improved:
            improved = False
            for idx in ((0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2), (2, 0), (2, 1)):
                for delta in (step, -step):
                    T = H.copy()
                    if idx[0] == 2 and idx[1] == 2:
                        continue
                    T[idx] += delta * (0.0005 if idx[0] == 2 else 1.0)
                    s = score(T, S)
                    if s > best + 1e-5:
                        best, H, improved = s, T, True
    return H, best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cells", required=True)
    ap.add_argument("--probe", required=True)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--thr", type=float, default=0.0)
    args = ap.parse_args()

    data = json.load(open(args.cells, encoding="utf-8"))
    H0 = np.array(data["homography"], dtype=np.float64)
    S, _ = seam_image(args.probe)
    s0 = score(H0, S)
    print(f"初始 seam 分 {s0:.4f}")
    H, s1 = refine(H0, S)
    print(f"精修 seam 分 {s1:.4f}（+{(s1 - s0) / max(s0, 1e-6) * 100:.1f}%）")

    per = {}
    for k in range(1, KMAX + 1):
        for j in range(1, JMAX + 1):
            pts = edges_of(cell_quad(H, k, j))
            h, w = S.shape
            xs = np.clip(pts[:, 0].round().astype(int), 0, w - 1)
            ys = np.clip(pts[:, 1].round().astype(int), 0, h - 1)
            per[(k, j)] = float(S[ys, xs].mean())

    vals = np.array(list(per.values()))
    thr = args.thr if args.thr > 0 else float(np.percentile(vals, 55))
    print(f"seam 分 中位 {np.median(vals):.3f} 阈值 {thr:.3f}")
    print("     " + "".join(f"{k:>6}" for k in range(1, KMAX + 1)))
    for j in range(JMAX, 0, -1):
        row = "".join(f"{'O' if per[(k, j)] >= thr else '.':>6}" for k in range(1, KMAX + 1))
        print(f"j={j}  {row}")

    if args.write:
        data["homography"] = H.tolist()
        for c in data["cells"]:
            q = cell_quad(H, c["k"], c["j"])
            c["quad"] = [[round(float(x), 1), round(float(y), 1)] for x, y in q]
            c["center"] = [round(float(q[:, 0].mean()), 1), round(float(q[:, 1].mean()), 1)]
            c["seam"] = round(per[(c["k"], c["j"])], 3)
            if (c["k"], c["j"]) in per:
                c["nature"] = "ground" if per[(c["k"], c["j"])] >= thr else "none"
        json.dump(data, open(args.cells, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"已写回 {args.cells}")


if __name__ == "__main__":
    main()
