"""自动借用助战干员（物资调配处 → 选配助战 30 格）。

实测链路（2026-12-08 夜间，全部真机验证）：
  1. 协议主界面右侧「物资调配处」(1717,280) → 「选配助战」页签 (333,58)
  2. 助战线每一列是一个干员位，y≈882 是操作行：
       - 已借 → 红色 ✗（点它取消）
       - 没借 → 「去借用」（点它进借用弹窗）
     上格标「未持有」= box 里没有这个干员
  3. 借用弹窗：右上「更新列表」(1855,62) 刷新，**命中是随机的**，
     实测 55 次里第 25 次出过、另一次第 7 次就出，所以循环要开到 80+
  4. 命中时第一列出现一张竖卡（x 165-385），点它底部 (259,900) 即完成借用，
     计数 29/30 → 30/30

用法：
    from tools import borrow
    borrow.ensure_full(dev)                 # 补齐到 30
    borrow.borrow_at(dev, 337)              # 只借第一列
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
from PIL import Image

from core.device import Device
from core import grid

# ---- 借用弹窗里「有没有刷出卡」的判据 ----
CARD_STRIP = (165, 130, 385, 950)     # 第一列的竖条带
EMPTY_MEAN = 210.0                    # 条带均值 >= 这个数 = 空列表

MAX_REFRESH = 80                      # 单次借用最多刷多少次
REFRESH_GAP = 1.5                     # 每次刷新的间隔（黑条约 0.6s 后回落）


def _xy(calib_path: str):
    return tuple(int(v) for v in grid.resolve_xy(grid.load(), calib_path))


def _gray(png) -> np.ndarray:
    return np.asarray(Image.open(png).convert("L"))


def enter(dev: Device, shop_wait: float = 1.8) -> None:
    """从协议主界面进「物资调配处」并切到「选配助战」。"""
    dev.tap(*_xy("screens.hf.borrow_entry"))
    time.sleep(shop_wait)
    dev.tap(*_xy("screens.hf.borrow_tab"))
    time.sleep(1.2)


def strip_mean(png) -> float:
    x0, y0, x1, y1 = CARD_STRIP
    return float(_gray(png)[y0:y1, x0:x1].mean())


def has_card(png) -> bool:
    return strip_mean(png) < EMPTY_MEAN


def refresh(dev: Device, png_path: str = "shots/borrow/_r.png") -> float:
    """点一次「更新列表」，返回刷新后的条带均值。"""
    Path(png_path).parent.mkdir(parents=True, exist_ok=True)
    dev.tap(*_xy("screens.hf.borrow_refresh"))
    time.sleep(REFRESH_GAP)
    dev.capture_png(png_path)
    return strip_mean(png_path)


def borrow_at(dev: Device, col_x: int, max_tries: int = MAX_REFRESH,
              shot_dir: str = "shots/borrow") -> dict:
    """点某一列的「去借用」，循环刷新直到出卡，然后点卡底完成借用。

    返回 {"ok": bool, "tries": int, "col": x, "shot": 最后一张截图}
    """
    Path(shot_dir).mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%H%M%S")
    dev.tap(int(col_x), int(_xy("screens.hf.borrow_slot_y")[1]))
    time.sleep(1.8)
    enter_shot = f"{shot_dir}/col-{col_x}-{stamp}-0_popup.png"
    dev.capture_png(enter_shot)
    if has_card(enter_shot):
        # 上一张卡还留着，直接借
        dev.tap(*_xy("screens.hf.borrow_pick"))
        time.sleep(1.6)
        dev.capture_png(f"{shot_dir}/col-{col_x}-{stamp}-9_done.png")
        return {"ok": True, "tries": 0, "col": col_x, "shot": enter_shot}

    tries = 0
    for i in range(max_tries):
        tries = i + 1
        m = refresh(dev, f"{shot_dir}/_r-{col_x}.png")
        if m < EMPTY_MEAN:
            break
    else:
        dev.capture_png(f"{shot_dir}/col-{col_x}-{stamp}-fail.png")
        return {"ok": False, "tries": tries, "col": col_x, "why": "no_card"}

    shot = f"{shot_dir}/col-{col_x}-{stamp}-1_card.png"
    dev.capture_png(shot)
    dev.tap(*_xy("screens.hf.borrow_pick"))
    time.sleep(1.6)
    done = f"{shot_dir}/col-{col_x}-{stamp}-2_done.png"
    dev.capture_png(done)
    return {"ok": True, "tries": tries, "col": col_x, "shot": done}


def cancel_at(dev: Device, col_x: int, wait: float = 1.2) -> None:
    """点某一列的 ✗ 取消已借的干员。"""
    dev.tap(int(col_x), int(_xy("screens.hf.borrow_slot_y")[1]))
    time.sleep(wait)


def ensure_full(dev: Device, rounds: int = 6, cols: int | None = None) -> dict:
    """把当前屏可见的空位逐个借上，按列从左到右。

    cols 默认取 calib 里的 screens.hf.borrow_cols。
    """
    xs = cols or [int(v) for v in grid.resolve_xy(grid.load(), "screens.hf.borrow_cols")]
    done = []
    for x in xs:
        r = borrow_at(dev, x)
        done.append(r)
        if not r["ok"]:
            break          # 一张刷不出来就别硬刷了，先报出来
    return {"runs": done, "ok_all": all(r["ok"] for r in done)}
