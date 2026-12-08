# -*- coding: utf-8 -*-
"""基本操作自检：购买 / 放置 / 装备 / 替换 / 出售。

核心思路：**每动一次之前都重新截图定位**。
这个界面每做一次操作镜头就会漂一点，写死坐标点十次有三次会点空——
所以任何"点/拖"都必须是「截图 → 按颜色或质心算出坐标 → 立刻动」。

用法：
    python tools/ops_test.py equip            # 测装备
    python tools/ops_test.py replace          # 测替换
    python tools/ops_test.py all
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.device import Device  # noqa: E402

SHOTS = ROOT / "shots"


# ---------------- 基础 ----------------
def snap(dev: Device, name: str) -> np.ndarray:
    out = SHOTS / f"{name}.png"
    subprocess.run(
        [sys.executable, str(ROOT / "core" / "cli.py"), "shot", "--out", str(out)],
        check=True, cwd=ROOT, stdout=subprocess.DEVNULL,
    )
    return np.asarray(Image.open(out).convert("RGB")).astype(int)


def dark_centroid(a: np.ndarray, box: tuple[int, int, int, int], thresh: int = 260):
    """box=(x0,y0,x1,y1) 内最暗像素的质心——用来抓干员/道具精灵。"""
    x0, y0, x1, y1 = box
    sub = a[y0:y1, x0:x1]
    mask = sub.sum(axis=2) < thresh
    ys, xs = np.nonzero(mask)
    if len(xs) < 200:
        return None
    return int(xs.mean()) + x0, int(ys.mean()) + y0


def color_centroid(a: np.ndarray, box, pred):
    x0, y0, x1, y1 = box
    sub = a[y0:y1, x0:x1]
    r, g, b = sub[:, :, 0], sub[:, :, 1], sub[:, :, 2]
    mask = pred(r, g, b)
    ys, xs = np.nonzero(mask)
    if len(xs) < 120:
        return None
    return int(xs.mean()) + x0, int(ys.mean()) + y0


def item_xy(a: np.ndarray, box=(600, 560, 1800, 900)):
    """虹彩活血饮料那种紫粉色道具：紫管+粉液。"""
    return color_centroid(a, box, lambda r, g, b: (b > 130) & (r > 90) & (g < 110) & (b - g > 60))


def unit_near(a: np.ndarray, guess: tuple[int, int], pad: int = 170):
    """在猜测点附近找干员（暗像素质心），避免抓到旁边另一个干员。"""
    gx, gy = guess
    return dark_centroid(a, (gx - pad, gy - pad, gx + pad, gy + pad), thresh=300)


# ---------------- 操作 ----------------
def do_equip(dev: Device, unit_guess: tuple[int, int]) -> bool:
    a = snap(dev, "ops-equip-0")
    it = item_xy(a)
    if it is None:
        print("  [装备] 场上没找到可拖的道具（先买一张装备卡）")
        return False
    un = unit_near(a, unit_guess)
    if un is None:
        print(f"  [装备] {unit_guess} 附近没找到干员")
        return False
    print(f"  [装备] 道具 {it} → 干员 {un}")
    dev.drag_dd(it[0], it[1], un[0], un[1], ms=1300)
    time.sleep(1.2)
    snap(dev, "ops-equip-1")
    return True


def do_replace(dev: Device, bench_tile: tuple[int, int], occupied_guess: tuple[int, int]) -> bool:
    """把整备区干员拖到已占用格上，看是否顶替/换位。"""
    a = snap(dev, "ops-repl-0")
    un = unit_near(a, bench_tile, pad=200)
    if un is None:
        print("  [替换] 整备区没找到待放干员")
        return False
    tgt = unit_near(a, occupied_guess, pad=170)
    if tgt is None:
        print("  [替换] 目标格附近没找到已上阵干员")
        return False
    print(f"  [替换] 整备区 {un} → 已占用格 {tgt}")
    dev.drag_dd(un[0], un[1], tgt[0], tgt[1], ms=1300)
    time.sleep(1.3)
    snap(dev, "ops-repl-1")
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", nargs="?", default="all", choices=["equip", "replace", "all"])
    ap.add_argument("--unit", nargs=2, type=int, default=[809, 337])
    ap.add_argument("--bench", nargs=2, type=int, default=[1250, 700])
    args = ap.parse_args()

    dev = Device()
    ok = True
    if args.what in ("equip", "all"):
        ok &= do_equip(dev, tuple(args.unit))
    if args.what in ("replace", "all"):
        ok &= do_replace(dev, tuple(args.bench), tuple(args.unit))
    print("结果图见 shots/ops-*.png；ok =", ok)
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
