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


def learn(img: np.ndarray, kind: str, value: int, overwrite: bool = False) -> list[int]:
    """已知这一帧的真实数值时，把它的每个数位存成模板（自监督补模板）。

    前提：数位个数与 value 的十进制位数一致，否则一个都不存（对不上宁可不要）。
    只在模板缺失时写；overwrite=True 才覆盖。返回本次新存下的数位列表。
    """
    from PIL import Image
    s = str(int(value))
    cs = cells(img, kind)
    if len(cs) != len(s):
        return []
    tpl = templates(kind)
    saved: list[int] = []
    for ch, c in zip(s, cs):
        d = int(ch)
        if d in tpl and not overwrite:
            continue
        bit = _norm(c) > 0.5
        if bit.sum() < 20:
            continue
        Image.fromarray((bit * 255).astype(np.uint8)).save(_tdir(kind) / f"{d}.png")
        _tpl_cache.pop(kind, None)
        tpl = templates(kind)
        saved.append(d)
    return saved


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

# ── 「剩余可放置角色：N」读数（开战判据）─────────────────────────────────────
# 位置：右侧提示条，数字在 (1868..1916, 685..732)，白字、字号 30×36 左右。
# 这是游戏自己给出的「本回合还能上几个人」，比我们自己数空格准得多：
#   N > 0 → 继续摆人；N == 0 → 立即「准备就绪」。
PLACE_LEFT_BOX = (1864, 682, 1918, 734)
PLACE_LEFT_DIR = "assets/digits/place_left"


def _pl_load(png):
    from core import vision
    return vision._load(png) if isinstance(png, str) else png


def _pl_glyphs(img):
    """切出数字的字形框（白字），返回 [(x,y,w,h)]，按 x 排序。"""
    import numpy as np, cv2
    x0, y0, x1, y1 = PLACE_LEFT_BOX
    crop = img[y0:y1, x0:x1]
    if crop.size == 0:
        return [], crop
    g = crop.mean(axis=2)
    mask = (g > 175).astype(np.uint8) * 255
    n, _, st, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = st[i]
        if 12 <= h <= 50 and 5 <= w <= 40 and area >= 45:
            out.append((x, y, w, h))
    out.sort(key=lambda t: t[0])
    return out, crop


def place_left(png, save_new=True):
    """读「剩余可放置角色：N」。模板没见过这个数字时返回 None 并存一张样本。"""
    import os
    import numpy as np
    from PIL import Image
    img = _pl_load(png)
    glyphs, crop = _pl_glyphs(img)
    if not glyphs:
        return None
    os.makedirs(PLACE_LEFT_DIR, exist_ok=True)
    tpls = []
    for fn in sorted(os.listdir(PLACE_LEFT_DIR)):
        if not fn.endswith(".png"):
            continue
        try:
            tpls.append((int(fn.split("_")[0]), Image.open(os.path.join(PLACE_LEFT_DIR, fn)).convert("L")))
        except Exception:
            continue
    digits = ""
    for (x, y, w, h) in glyphs:
        glyph = Image.fromarray(crop[y:y + h, x:x + w]).convert("L").resize((24, 32))
        arr = np.asarray(glyph, dtype=float)
        best, best_d = None, 1e9
        for (d, t) in tpls:
            ta = np.asarray(t.resize((24, 32)), dtype=float)
            dist = float(np.abs(arr - ta).mean())
            if dist < best_d:
                best, best_d = d, dist
        if best is None or best_d > 55:
            if save_new and best is not None:
                glyph.save(os.path.join(PLACE_LEFT_DIR, f"??_{len(os.listdir(PLACE_LEFT_DIR)):02d}.png"))
            return None
        digits += str(best)
    try:
        return int(digits)
    except ValueError:
        return None

def place_left_slide(png, region=(1480, 655, 1920, 780)):
    """在右侧提示条里滑动匹配数字模板，返回读数（目前只有 0 的模板）。

    比"先固定框再切字形"稳：位置会随数字位数左右移动，固定框很容易切空。
    """
    import os
    import numpy as np
    import cv2
    from core import vision
    img = vision._load(png) if isinstance(png, str) else png
    x0, y0, x1, y1 = region
    roi = img[y0:y1, x0:x1]
    if roi.size == 0:
        return None
    gray = cv2.cvtColor(roi, cv2.COLOR_RGB2GRAY) if roi.ndim == 3 else roi
    best = (0.0, None)
    if not os.path.isdir(PLACE_LEFT_DIR):
        return None
    for fn in os.listdir(PLACE_LEFT_DIR):
        if not fn.startswith("0") and not fn.split("_")[0].isdigit():
            continue
        try:
            tpl = cv2.imread(os.path.join(PLACE_LEFT_DIR, fn), cv2.IMREAD_GRAYSCALE)
        except Exception:
            continue
        if tpl is None:
            continue
        for sc in (0.8, 1.0, 1.2, 1.5):
            t = cv2.resize(tpl, None, fx=sc, fy=sc)
            if t.shape[0] >= gray.shape[0] or t.shape[1] >= gray.shape[1]:
                continue
            res = cv2.matchTemplate(gray, t, cv2.TM_CCOEFF_NORMED)
            v = float(res.max())
            if v > best[0]:
                best = (v, fn.split("_")[0])
    if best[1] is not None and best[0] >= 0.62:
        try:
            return int(best[1])
        except ValueError:
            return None
    return None
