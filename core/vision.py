"""视觉层：模板匹配 + 标注。装了 opencv 就用 cv2，没装走 numpy FFT 兜底。

为什么需要：AI 看图能认字，但认不出「同一个按钮在两次截图里差 3 个像素」。
所以固定 UI（购买、刷新、准备、技能键）用模板匹配锁死坐标，AI 只判断语义。
"""

from __future__ import annotations

import numpy as np

try:  # 有 cv2 走 cv2
    import cv2  # type: ignore

    HAS_CV2 = True
except Exception:  # pragma: no cover
    HAS_CV2 = False

from PIL import Image, ImageDraw

from pathlib import Path


def load_rgb(path: str | Path) -> np.ndarray:
    return np.array(Image.open(path).convert("RGB"))


def save_rgb(arr: np.ndarray, path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr).save(p)
    return p


def to_gray(rgb: np.ndarray) -> np.ndarray:
    if rgb.ndim == 3:
        return (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]).astype(np.float32)
    return rgb.astype(np.float32)


def _ncc_fft(screen_gray: np.ndarray, tpl_gray: np.ndarray) -> np.ndarray:
    """归一化互相关（FFT 实现），返回同尺寸得分图。没有 cv2 时的兜底。"""
    sh, sw = screen_gray.shape
    th, tw = tpl_gray.shape
    if th > sh or tw > sw:
        return np.zeros((1, 1), dtype=np.float32)
    s = screen_gray - screen_gray.mean()
    t = tpl_gray - tpl_gray.mean()
    t_norm = np.sqrt((t * t).sum())
    if t_norm == 0:
        return np.zeros((sh - th + 1, sw - tw + 1), dtype=np.float32)

    # 相关 = IFFT(FFT(s) * conj(FFT(t_padded)))
    fh, fw = 1 << (sh - 1).bit_length(), 1 << (sw - 1).bit_length()
    S = np.fft.rfft2(s, s=(fh, fw))
    T = np.fft.rfft2(t, s=(fh, fw))
    corr = np.fft.irfft2(S * np.conj(T), s=(fh, fw))
    corr = corr[: sh - th + 1, : sw - tw + 1]

    # 局部平方和 → 局部分母
    ones = np.ones((th, tw), dtype=np.float32)
    Os = np.fft.rfft2(np.ones_like(s), s=(fh, fw))
    Ot = np.fft.rfft2(ones, s=(fh, fw))
    local_sum = np.fft.irfft2(Os * np.conj(Ot), s=(fh, fw))[: sh - th + 1, : sw - tw + 1]
    Os2 = np.fft.rfft2(s * s, s=(fh, fw))
    local_sq = np.fft.irfft2(Os2 * np.conj(Ot), s=(fh, fw))[: sh - th + 1, : sw - tw + 1]
    n = th * tw
    var = np.maximum(local_sq - local_sum**2 / n, 1e-6)
    return (corr / (np.sqrt(var) * t_norm)).astype(np.float32)


def match(
    screen_rgb: np.ndarray,
    tpl_rgb: np.ndarray,
    threshold: float = 0.85,
    max_hits: int = 20,
) -> list[dict]:
    """返回 [{x,y,w,h,score}]，x/y 是模板左上角。"""
    th, tw = tpl_rgb.shape[:2]
    if HAS_CV2:
        res = cv2.matchTemplate(screen_rgb, tpl_rgb, cv2.TM_CCOEFF_NORMED)
        ys, xs = np.where(res >= threshold)
        hits = [
            {"x": int(x), "y": int(y), "w": tw, "h": th, "score": float(res[y, x])}
            for y, x in zip(ys, xs)
        ]
    else:
        res = _ncc_fft(to_gray(screen_rgb), to_gray(tpl_rgb))
        ys, xs = np.where(res >= threshold)
        hits = [
            {"x": int(x), "y": int(y), "w": tw, "h": th, "score": float(res[y, x])}
            for y, x in zip(ys, xs)
        ]
    hits.sort(key=lambda h: -h["score"])
    # 去重：合并中心距离小于半个模板的命中
    kept: list[dict] = []
    for h in hits:
        cx, cy = h["x"] + tw / 2, h["y"] + th / 2
        if all(abs(cx - (k["x"] + tw / 2)) > tw / 2 or abs(cy - (k["y"] + th / 2)) > th / 2 for k in kept):
            kept.append(h)
        if len(kept) >= max_hits:
            break
    return kept


def find_one(screen_rgb: np.ndarray, tpl_rgb: np.ndarray, threshold: float = 0.85) -> dict | None:
    hits = match(screen_rgb, tpl_rgb, threshold, max_hits=1)
    return hits[0] if hits else None


def center(hit: dict) -> tuple[int, int]:
    return hit["x"] + hit["w"] // 2, hit["y"] + hit["h"] // 2


def annotate(screen_rgb: np.ndarray, hits: list[dict], labels: list[str] | None = None) -> np.ndarray:
    img = Image.fromarray(screen_rgb.copy())
    draw = ImageDraw.Draw(img)
    for i, h in enumerate(hits):
        draw.rectangle([h["x"], h["y"], h["x"] + h["w"], h["y"] + h["h"]], outline=(255, 0, 0), width=3)
        text = (labels[i] if labels else "") + f" {h['score']:.2f} ({h['x']},{h['y']})"
        draw.text((h["x"] + 4, max(0, h["y"] - 14)), text, fill=(255, 255, 0))
    return np.array(img)
