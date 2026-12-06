# -*- coding: utf-8 -*-
"""买一张卡 → 把它拖到指定格 → 设朝向，一条命令跑完。

为什么要这个脚本：`input draganddrop` 只在带时长时有效（详见 core/device.py::drag_dd），
而整备区精灵的命中点每次都要现场量（布局会漂）。所以流程固定成：

    1) 点卡（选中）→ 再点卡（确认购买）
    2) 截屏，用"最暗像素的质心"在整备区找刚买到的精灵
    3) drag_dd 精灵 → 目标格
    4) drag_dd 目标格 → 目标格右侧（设朝向）
    5) 每步落一张图，方便回看

用法：
    python tools/place_once.py --card 1290 860 --tile 900 480 [--facing 150] [--dry]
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


def grab(dev: Device, name: str) -> np.ndarray:
    out = SHOTS / f"{name}.png"
    subprocess.run(
        [sys.executable, str(ROOT / "core" / "cli.py"), "shot", "--out", str(out)],
        check=True,
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
    )
    return np.asarray(Image.open(out).convert("RGB")).astype(int)


def deck_centroid(a: np.ndarray) -> tuple[int, int] | None:
    """整备区（底部木台上方那条）里最暗的一簇 = 待放置干员。"""
    x0, x1, y0, y1 = 1050, 1600, 520, 820
    sub = a[y0:y1, x0:x1]
    mask = sub.sum(axis=2) < 260
    ys, xs = np.nonzero(mask)
    if len(xs) < 300:
        return None
    return int(xs.mean()) + x0, int(ys.mean()) + y0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--card", nargs=2, type=int, required=True, help="商店卡中心 全分辨率坐标")
    ap.add_argument("--tile", nargs=2, type=int, required=True, help="目标格 全分辨率坐标")
    ap.add_argument("--facing", type=int, default=150, help="朝向拖拽距离(px)，正数=向右")
    ap.add_argument("--drag-ms", type=int, default=1200)
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()

    dev = Device()
    cx, cy = args.card
    tx, ty = args.tile

    print(f"[1] 点卡 {cx},{cy} → 再点一次确认购买")
    if args.dry:
        print("    (dry) 跳过")
    else:
        dev.tap(cx, cy)
        time.sleep(0.8)
        dev.tap(cx, cy)
        time.sleep(1.2)

    a = grab(dev, "place-1-bought")
    c = deck_centroid(a)
    if c is None:
        print("!! 整备区没有找到刚买到的干员（可能没买成功，或精灵被挡住）")
        return 2
    ux, uy = c
    print(f"[2] 整备区精灵 ≈ ({ux},{uy})")

    print(f"[3] drag_dd 精灵 → 格 ({tx},{ty})，{args.drag_ms}ms")
    if not args.dry:
        dev.drag_dd(ux, uy, tx, ty, ms=args.drag_ms)
        time.sleep(1.0)
    grab(dev, "place-2-hover")

    fx = tx + args.facing
    print(f"[4] 设朝向 → ({fx},{ty})")
    if not args.dry:
        dev.drag_dd(tx, ty, fx, ty, ms=600)
        time.sleep(1.0)
    a2 = grab(dev, "place-3-done")

    left = deck_centroid(a2)
    print(f"[5] 结果图 shots/place-3-done.png；整备区剩余精灵质心 {left}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
