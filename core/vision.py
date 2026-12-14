"""识别层：把截图变成结构化数据（OCR + 颜色判定）。

只做"读"，不做"点"。所有坐标都是 1920×1080 设备坐标。

依赖 rapidocr-onnxruntime（纯 python，模型随包）。装不上时 import 失败，
调用方自己 try/except —— 本模块不静默降级，宁可报错也别给错数据。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

_engine = None


def _ocr():
    """RapidOCR 单例（首次加载模型约 1s，之后复用）。"""
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _engine = RapidOCR()
    return _engine


def _load(png) -> np.ndarray:
    """png 可以是路径或 ndarray，统一成 HxWx3 uint8。"""
    if isinstance(png, np.ndarray):
        return png if png.ndim == 3 else np.stack([png] * 3, axis=-1)
    from PIL import Image
    return np.asarray(Image.open(png).convert("RGB"))


SHOP_CARD_BAND = (0.62, 0.86)      # 商店卡片列的竖直范围（占整图比例）
SHOP_CARD_Y = 888                  # 点卡片的 y（卡面下半截，避开价格圈）


SHOP_SLOTS = (776, 995, 1282, 1512)   # 商店四张卡的槽位中心 x（设备坐标，固定不居中）
SHOP_CARD_Y = 888                     # 点卡片的 y


def shop_slots(img, box_h: int = 130) -> list[dict]:
    """商店四个卡槽分别有没有卡。

    判据：有卡的槽中间是人物立绘，亮度明显高（实测 V≈96）；空槽显示
    [NO INFO]，是深灰（V≈70）。用 max 通道均值当 V，不用转 HSV。
    """
    img = _load(img)
    h, w = img.shape[:2]
    sx, sy = w / 1920.0, h / 1080.0
    out = []
    for x in SHOP_SLOTS:
        cx = int(x * sx)
        y0 = max(0, int((SHOP_CARD_Y - box_h) * sy))
        y1 = int((SHOP_CARD_Y + 20) * sy)
        half = int(70 * sx)
        a = img[y0:y1, max(0, cx - half):cx + half]
        if not a.size:
            out.append({"x": x, "has_card": False, "v": 0.0, "edge": 0.0})
            continue
        v = float(a.max(axis=2).mean())
        prof = a.max(axis=2).mean(axis=0)
        edge = float(np.abs(np.diff(prof)).max())
        # 两条判据取并：
        #   v     —— 有卡的槽是人物立绘，亮度明显高（≈96~113）；空槽 [NO INFO] 深灰（≈70~73）。
        #            刚买不起的卡会被压暗，edge 会掉到 5 左右，这时只能靠 v。
        #   edge  —— 卡框边界让列亮度剖面跳一下；空槽很平（≈3），有卡通常 ≥10。
        # 实测四帧（含买完一张后的暗卡）全部判对：776(73.5,3.1)F 995(104.8,12.2)T
        # 1282(112.6,5.0)T 1512(69.7,7.7)F。
        has = (v > 88.0) or (edge > 12.0)
        out.append({"x": x, "has_card": has, "v": round(v, 1), "edge": round(edge, 1)})
    return out


def card_centers(img, band: tuple[float, float] = SHOP_CARD_BAND,
                 min_w: int = 90, dark: int = 95) -> list[int]:
    """按列亮度切出商店里每张卡的屏幕中心 x。

    卡面是低亮度大块、卡与卡之间有亮缝，所以按列均值 < dark 找连续暗带。
    卡少于四张时卡片会居中，固定坐标会点空，所以每次都要现量。
    """
    img = _load(img)
    h, w = img.shape[:2]
    y0, y1 = int(h * band[0]), int(h * band[1])
    col = img[y0:y1].mean(axis=(0, 2))
    m = col < dark
    out, run = [], None
    for x, d in enumerate(m):
        if d and run is None:
            run = x
        elif not d and run is not None:
            if x - run > min_w:
                out.append((run + x) // 2)
            run = None
    if run is not None and w - run > min_w:
        out.append((run + w) // 2)
    return out


def ocr_region(img: np.ndarray, box: tuple[int, int, int, int],
               scale: float = 1.0) -> list[dict]:
    """对一个矩形区做 OCR。

    box = (x0, y0, x1, y1)，设备坐标。scale>1 时先放大再识别（小字用）。
    返回 [{"text", "conf", "x", "y"}]，x/y 是**设备坐标**的左上角。
    """
    x0, y0, x1, y1 = box
    crop = img[y0:y1, x0:x1]
    if crop.size == 0:
        return []
    if scale != 1.0:
        from PIL import Image
        im = Image.fromarray(crop)
        crop = np.asarray(im.resize(
            (int(im.width * scale), int(im.height * scale)), Image.LANCZOS))
    res, _ = _ocr()(crop)
    out = []
    for box_pts, text, conf in (res or []):
        xs = [p[0] / scale for p in box_pts]
        ys = [p[1] / scale for p in box_pts]
        out.append({
            "text": str(text).strip(),
            "conf": float(conf),
            "x": int(x0 + min(xs)),
            "y": int(y0 + min(ys)),
        })
    return out


# ---------------- 商店 ----------------

SHOP_CARD_HALF = 140                        # 每张卡名字区的左右半宽
SHOP_CARD_BAND = (950, 1080)                # 名字区上下界（含上方盟约标签）
CARD_XS = (776, 995, 1282, 1512)            # calib: screens.hf.shop_cards 的 x


def read_store(png) -> list[dict]:
    """读商店 4 张卡：名字 + 盟约标签。**认不出的卡 name 为 None**，不猜。

    做法：每张卡单独框一块做 OCR（整行一起框会被 RapidOCR 连成一条文本行）。
    卡名永远在最下面那一行，上方是盟约标签 —— 按 y 分开。
    """
    img = _load(png)
    cards = []
    for i, cx in enumerate(CARD_XS):
        rows = [r for r in ocr_region(
            img, (cx - SHOP_CARD_HALF, SHOP_CARD_BAND[0],
                  cx + SHOP_CARD_HALF, SHOP_CARD_BAND[1]))
            if r["conf"] >= 0.4]
        if not rows:
            cards.append({"idx": i, "name": None, "tags": [], "x": cx})
            continue
        best = max(rows, key=lambda r: (r["y"], r["conf"]))
        tags = [r["text"] for r in rows if r["y"] < best["y"] - 20]
        cards.append({"idx": i, "name": best["text"], "conf": round(best["conf"], 2),
                      "tags": tags, "x": cx})
    return cards


# ---------------- 顶部状态栏 ----------------

ROUND_BAND = (560, 10, 760, 70)      # 「回合 N」
MONEY_BAND = (1660, 620, 1810, 700)  # 资金数字
LEVEL_BAND = (640, 690, 780, 780)    # 等级徽章


def _first_int(rows: list[dict]) -> int | None:
    """从 OCR 结果里抽第一个整数（容忍「x12」「12/16」这类）。"""
    import re
    for r in sorted(rows, key=lambda t: -t["conf"]):
        m = re.search(r"\d+", r["text"])
        if m:
            return int(m.group())
    return None


def read_round(png) -> int | None:
    img = _load(png)
    return _first_int(ocr_region(img, ROUND_BAND, scale=2.0))


def read_money(png) -> int | None:
    img = _load(png)
    return _first_int(ocr_region(img, MONEY_BAND, scale=2.0))


def read_level(png) -> int | None:
    img = _load(png)
    return _first_int(ocr_region(img, LEVEL_BAND, scale=2.0))
