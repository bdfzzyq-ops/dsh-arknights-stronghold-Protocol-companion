"""数字识别：不走 OCR，走模板匹配。

为什么不用 OCR：RapidOCR 对游戏里的单字符数字（「回合 6」的 6、资金「3」）
det 阶段就检不出来，试过放大 4/8 倍、灰度、反相、关检测，全部返回空。
这游戏的数字字体固定、位置固定、颜色固定，模板匹配反而更稳。

两种数字，两套取法：

- round：白底黑字框里的黑字，取法 = 找白框 → 框内暗像素 → 连通域
- money：深色条上的黄字，取法 = 黄色掩码 → 连通域 → 丢掉菱形图标

模板存在 assets/digits/<kind>/<数字>.png，用户第一次遇到某数字时自动补。
模板不全时 read_number 返回 None（不猜）。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DIGIT_DIR = ROOT / "assets" / "digits"
DIGIT_W, DIGIT_H = 20, 28          # 归一化尺寸：宽度归一，高度按宽等比后居中

# 检索区（设备坐标 1920×1080）
ROUND_BOX = (712, 26, 812, 70)     # 「回合 N」的白框区（左边从 712 起，避开「回合」二字）
MONEY_BOX = (1765, 776, 1830, 816)  # 右下资金条里的数字区（左侧菱形图标在 1720~1762，已排除）


# ---------------- 基础 ----------------

def _gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 2:
        return img.astype(np.uint8)
    return (0.299 * img[..., 0] + 0.587 * img[..., 1] + 0.114 * img[..., 2]).astype(np.uint8)


def _comps(mask: np.ndarray, min_px: int = 12):
    """4-连通分量（图很小，BFS 够快）。返回 [(x0, y0, x1, y1, px)]。"""
    h, w = mask.shape
    seen = np.zeros((h, w), dtype=bool)
    out = []
    for y in range(h):
        row = mask[y]
        for x in range(w):
            if not row[x] or seen[y, x]:
                continue
            stack = [(y, x)]
            seen[y, x] = True
            ys, xs = [], []
            while stack:
                cy, cx = stack.pop()
                ys.append(cy)
                xs.append(cx)
                for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    ny, nx = cy + dy, cx + dx
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
            if len(ys) >= min_px:
                out.append((min(xs), min(ys), max(xs), max(ys), len(ys)))
    return out


def _dilate(mask: np.ndarray) -> np.ndarray:
    """3×3 膨胀一次：把抗锯齿断开的笔画连起来。"""
    d = mask.copy()
    d[1:, :] |= mask[:-1, :]
    d[:-1, :] |= mask[1:, :]
    d[:, 1:] |= mask[:, :-1]
    d[:, :-1] |= mask[:, 1:]
    return d


def _norm(bit: np.ndarray) -> np.ndarray:
    """二值块 → 固定尺寸浮点图（按高度等比缩放，水平居中）。"""
    from PIL import Image
    h, w = bit.shape
    if h == 0 or w == 0:
        return np.zeros((DIGIT_H, DIGIT_W), dtype=np.float32)
    s = DIGIT_H / h
    nw = max(1, int(round(w * s)))
    im = Image.fromarray((bit * 255).astype(np.uint8)).resize((nw, DIGIT_H), Image.LANCZOS)
    a = (np.asarray(im).astype(np.float32) / 255.0) > 0.4
    out = np.zeros((DIGIT_H, DIGIT_W), dtype=np.float32)
    if nw >= DIGIT_W:
        out[:] = a[:, :DIGIT_W]
    else:
        off = (DIGIT_W - nw) // 2
        out[:, off:off + nw] = a
    return out


# ---------------- 取数字块 ----------------

def _split_cols(mask: np.ndarray, gap: int = 2, min_w: int = 4):
    """按列投影切字符。比连通域稳：「3」的上下两段弧会断成两块，但列投影是连续的。"""
    if mask.size == 0:
        return []
    cols = mask.any(axis=0)
    segs, start, run = [], None, 0
    for i, v in enumerate(cols):
        if v:
            if start is None:
                start = i
            run = 0
        elif start is not None:
            run += 1
            if run >= gap:
                segs.append((start, i - run))
                start = None
    if start is not None:
        segs.append((start, len(cols) - 1))
    return [(a, b) for a, b in segs if b - a + 1 >= min_w]


def round_cells(img: np.ndarray) -> list[np.ndarray]:
    """回合白框里的黑字，按从左到右返回二值块。"""
    g = _gray(img)
    x0, y0, x1, y1 = ROUND_BOX
    sub = g[y0:y1, x0:x1]
    white = sub > 140
    if white.sum() < 150:
        return []
    ys, xs = np.nonzero(white)
    wx0, wx1 = int(xs.min()), int(xs.max())
    wy0, wy1 = int(ys.min()), int(ys.max())
    inner = sub[wy0:wy1 + 1, wx0:wx1 + 1]
    dark = inner < 150
    if dark.shape[0] > 6 and dark.shape[1] > 6:      # 框边算进暗区了，内缩
        dark[:2, :] = False
        dark[-2:, :] = False
        dark[:, :2] = False
        dark[:, -2:] = False
    rows = dark.any(axis=1)
    if not rows.any():
        return []
    top, bot = int(np.argmax(rows)), len(rows) - 1 - int(np.argmax(rows[::-1]))
    dark = dark[top:bot + 1]
    return [dark[:, a:b + 1].astype(np.float32) for a, b in _split_cols(dark)]


def money_cells(img: np.ndarray) -> list[np.ndarray]:
    """资金条上的数字。

    别用黄色掩码：那条金色外框也是黄的，一连通就成一个巨大矩形，跟数字分不开。
    数字 #F0C040 明显比外框 #8B6F1F 亮，灰度阈值 >165 能干净切开。
    """
    g = _gray(img)
    x0, y0, x1, y1 = MONEY_BOX
    sub = g[y0:y1, x0:x1]
    hi = sub > 165
    if hi.sum() < 40:
        return []
    hi = _dilate(hi)
    rows = hi.any(axis=1)
    top = int(np.argmax(rows))
    bot = len(rows) - 1 - int(np.argmax(rows[::-1]))
    hi = hi[top:bot + 1]
    return [hi[:, a:b + 1].astype(np.float32)
            for a, b in _split_cols(hi, gap=3, min_w=6)]


def cells(img: np.ndarray, kind: str = "round") -> list[np.ndarray]:
    return round_cells(img) if kind == "round" else money_cells(img)


# ---------------- 模板 ----------------

def _tdir(kind: str) -> Path:
    p = DIGIT_DIR / kind
    p.mkdir(parents=True, exist_ok=True)
    return p


_tpl_cache: dict[str, dict[int, np.ndarray]] = {}


def templates(kind: str = "round") -> dict[int, np.ndarray]:
    if kind not in _tpl_cache:
        from PIL import Image
        d = _tdir(kind)
        out: dict[int, np.ndarray] = {}
        for p in d.glob("*.png"):
            try:
                n = int(p.stem)
            except ValueError:
                continue
            a = np.asarray(Image.open(p).convert("L")).astype(np.float32) / 255.0
            out[n] = a > 0.4
        _tpl_cache[kind] = out
    return _tpl_cache[kind]


def save_template(digit: int, img: np.ndarray, kind: str = "round", idx: int = 0) -> bool:
    """把这张图里第 idx 个数字块存成模板。模板齐了就不用再存。"""
    from PIL import Image
    cs = cells(img, kind)
    if idx >= len(cs):
        return False
    # 单字符时取整块；多字符时按位置挑
    bit = _norm(cs[idx]) > 0.5
    if bit.sum() < 20:
        return False
    Image.fromarray((bit * 255).astype(np.uint8)).save(_tdir(kind) / f"{digit}.png")
    _tpl_cache.pop(kind, None)
    return True


def read_number(img: np.ndarray, kind: str = "round") -> int | None:
    """读数字。模板缺失或不够像就返回 None —— 不猜。"""
    cs = cells(img, kind)
    if not cs:
        return None
    tpl = templates(kind)
    if not tpl:
        return None
    digits: list[str] = []
    for c in cs:
        v = _norm(c)
        best, best_score = None, 0.0
        for n, t in tpl.items():
            inter = float(np.logical_and(v > 0.5, t).sum())
            union = float(np.logical_or(v > 0.5, t).sum()) or 1.0
            iou = inter / union
            if iou > best_score:
                best, best_score = n, iou
        if best is None or best_score < 0.62:
            return None                  # 有字符对不上，整串作废
        digits.append(str(best))
    try:
        return int("".join(digits))
    except ValueError:
        return None
