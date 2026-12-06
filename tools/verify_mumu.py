#!/usr/bin/env python
"""MuMu12 装机自检：ADB 能否连上 + 游戏里能不能"按住拖拽"。

用法:
    python tools/verify_mumu.py            # 只检测连接与坐标
    python tools/verify_mumu.py --drag     # 再做一次真实拖拽验证(会点屏幕)

判定标准（和雷电对比时用同一套）:
    - tap 有效：点开一张商店卡，卡片出现 "确认购买"/[NO INFO] 之类变化
    - 按住拖拽有效：按住整备区立绘 → 战场格出现大片亮绿 → 释放后棋盘区域像素差 > 5000
    过去在雷电上拖拽的棋盘 diff 只有 0~600，等于没收到"按住"。
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

GRAPH = (560, 200, 1500, 900)  # 战场区域(1920x1080)，用来算 diff


def adb_candidates() -> list[str]:
    out = []
    for p in (
        r"C:\Program Files\Netease\MuMuPlayer-12.0\shell\adb.exe",
        r"C:\Program Files\Netease\MuMuPlayer-12.0\shell\adb",
        r"C:\Program Files\Netease\MuMuPlayerGlobal-12.0\shell\adb.exe",
    ):
        if Path(p).exists():
            out.append(p)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--serial", default="127.0.0.1:16384", help="MuMu12 默认 16384，多开依次 16384+32*n")
    ap.add_argument("--adb", default="")
    ap.add_argument("--drag", action="store_true", help="做一次真实拖拽验证")
    args = ap.parse_args()

    adb = args.adb or (adb_candidates() or ["adb"])[0]
    print(f"[1] adb = {adb}")

    def sh(*a, timeout=20):
        r = subprocess.run([adb, "-s", args.serial, *a], capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")

    rc, out = sh("shell", "wm", "size")
    print(f"[2] wm size -> rc={rc} {out.strip()}")
    if rc != 0 or "Physical size" not in out:
        print("    ✗ 连不上。MuMu 里要先开：设置 → 其他 → ADB 调试(本地连接)，然后重跑。")
        return 2

    rc, out = sh("shell", "getprop", "ro.product.cpu.abi")
    print(f"[3] abi = {out.strip()}")

    from core.device import Device  # noqa: E402  延迟导入，先确认能连

    d = Device(serial=args.serial, adb=adb)
    shot = d.capture_array()
    print(f"[4] 截图 shape={shot.shape} capture_ms≈{getattr(d, 'last_capture_ms', 'n/a')}")

    if not args.drag:
        print("\n连接正常。加 --drag 再做拖拽验证。")
        return 0

    def board(img):
        x1, y1, x2, y2 = GRAPH
        return Image.fromarray(img[y1:y2, x1:x2]).convert("L")

    print("\n[5] 拖拽验证：先从整备区按住一张干员拖到战场中间")
    before = shot.copy()
    # 整备区中心 / 战场中间，按 1920x1080 估计；不中也没关系，看 diff 就知道
    d.drag(1230, 650, 1000, 470, hold_ms=1400, steps=24, step_ms=35)
    time.sleep(0.8)
    after = d.capture_array()
    a, b = np.asarray(board(before), dtype=np.int16), np.asarray(board(after), dtype=np.int16)
    diff = int(np.abs(a - b).sum())
    print(f"    棋盘 diff = {diff}  (雷电上按住拖拽的历史成绩: 0~600；真拖拽态应 > 5000)")
    if diff > 5000:
        print("    ✓ MuMu 上按住拖拽有效，可以把 Device 层固定到 MuMu。")
        return 0
    print("    ✗ 仍然没收到拖拽。先把实战画面截给我看，再决定下一步。")
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
