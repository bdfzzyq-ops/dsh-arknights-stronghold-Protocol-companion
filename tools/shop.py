"""商店操作：找卡位、双击买卡，不再手点坐标。"""
import time

import numpy as np
from PIL import Image


def card_centers(png, y_lo=0.62, y_hi=0.86):
    """按卡牌底部的暗色卡片区分列，返回每张卡的屏幕中心 x（1920 坐标系）。"""
    a = np.asarray(Image.open(png).convert("RGB")).astype(int)
    h, w = a.shape[:2]
    band = a[int(h * y_lo):int(h * y_hi)]
    # 卡牌框是低亮度大块，卡片间有亮缝
    col = band.mean(axis=(0, 2))
    dark = col < 95
    xs, out, run = 0, [], None
    for x, d in enumerate(dark):
        if d and run is None:
            run = x
        elif not d and run is not None:
            if x - run > 90:
                out.append((run + x) // 2)
            run = None
    if run is not None and w - run > 90:
        out.append((run + w) // 2)
    return out


def buy_at(dev, x, y, gap=0.42):
    """单击买卡。单击就成交，不用双击（早先误判成双击，现在统一单击）。"""
    dev.tap(int(x), int(y))
    time.sleep(1.4)


def buy_slot(dev, shot="shots/_shop.png", idx=0, y=850):
    """按第 idx 张卡（从左到右）买。"""
    dev.capture_png(shot)
    xs = card_centers(shot)
    if not xs:
        return {"ok": False, "why": "no_cards", "shot": shot}
    if idx >= len(xs):
        return {"ok": False, "why": "idx_out_of_range", "cards": xs}
    buy_at(dev, xs[idx], y)
    return {"ok": True, "x": xs[idx], "cards": xs}
