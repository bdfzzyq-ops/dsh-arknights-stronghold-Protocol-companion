"""把标定帧的坐标搬到另一帧（相机平移/缩放后仍能用）。

cli:
    python tools/cam_register.py --ref shots/p4.png --probe shots/p5.png
输出 2x3 仿射矩阵与内点数；供 nature_probe 等模块 import。
"""
import argparse

import cv2
import numpy as np


def register(ref_path, probe_path, max_features=6000, box=None):
    ref = cv2.imread(ref_path)
    prb = cv2.imread(probe_path)
    if ref is None or prb is None:
        raise FileNotFoundError(f"读不到 {ref_path} / {probe_path}")
    g1 = cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY)
    g2 = cv2.cvtColor(prb, cv2.COLOR_BGR2GRAY)
    mask = None
    if box:
        mask = np.zeros(g1.shape, dtype=np.uint8)
        mask[box[1]:box[3], box[0]:box[2]] = 255
    orb = cv2.ORB_create(nfeatures=max_features, fastThreshold=8)
    k1, d1 = orb.detectAndCompute(g1, mask)
    k2, d2 = orb.detectAndCompute(g2, None)
    if d1 is None or d2 is None:
        raise RuntimeError("特征提取失败")
    bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    matches = sorted(bf.match(d1, d2), key=lambda m: m.distance)[:800]
    src = np.float32([k1[m.queryIdx].pt for m in matches]).reshape(-1, 1, 2)
    dst = np.float32([k2[m.trainIdx].pt for m in matches]).reshape(-1, 1, 2)
    M, inliers = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC,
                                             ransacReprojThreshold=3.0)
    if M is None:
        raise RuntimeError("仿射估计失败")
    n_in = int(inliers.sum()) if inliers is not None else 0
    return M, n_in, len(matches)


def apply(M, pt):
    x, y = pt
    return (M[0, 0] * x + M[0, 1] * y + M[0, 2],
            M[1, 0] * x + M[1, 1] * y + M[1, 2])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", required=True)
    ap.add_argument("--probe", required=True)
    ap.add_argument("--box", default="")
    args = ap.parse_args()
    box = [int(v) for v in args.box.split(",")] if args.box else None
    M, n_in, n_all = register(args.ref, args.probe, box=box)
    scale = float(np.hypot(M[0, 0], M[1, 0]))
    print(f"inliers {n_in}/{n_all}  scale {scale:.4f}  tx {M[0, 2]:.1f} ty {M[1, 2]:.1f}")
    print(np.round(M, 4).tolist())


if __name__ == "__main__":
    main()

