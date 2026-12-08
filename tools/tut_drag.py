"""把整备区里的干员拖到战场指定点（教程用）。

两段式：第一段把干员拖到目标格（此时只是"拿在手上"），第二段从目标格朝朝向推 120px 才落子。

用法:
  python tools/tut_drag.py --to 1033,492 --two-phase
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.device import Device
from core import battle as B

FACE = {"right": (1, 0), "left": (-1, 0), "up": (0, -1), "down": (0, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--to", required=True, help="目标屏幕坐标 x,y")
    ap.add_argument("--grab-dy", type=int, default=-25)
    ap.add_argument("--ms", type=int, default=1400)
    ap.add_argument("--band", default="880,560,1500,820", help="x0,y0,x1,y1")
    ap.add_argument("--two-phase", action="store_true", help="第二段朝朝向推 120px 落子")
    ap.add_argument("--facing", default="right", choices=list(FACE))
    ap.add_argument("--out", default="shots/tut_drag.png")
    a = ap.parse_args()

    tx, ty = [int(v) for v in a.to.split(",")]
    band = tuple(int(v) for v in a.band.split(","))

    dev = Device()
    img = B.snap(dev, "shots/_tut_pre.png")
    c = B.bench_sprite(img, band=band)
    print("bench_sprite:", c)
    if c is None:
        print("ERROR: 没找到整备区里的干员")
        return 1

    sx, sy = int(c[0]), int(c[1] + a.grab_dy)
    dev.drag_dd(sx, sy, tx, ty, a.ms)
    print(f"stage1 drag ({sx},{sy}) -> ({tx},{ty})")
    time.sleep(1.0)
    mid = "shots/_tut_mid.png"
    dev.capture_png(mid)
    print("hover cell:", B.unit_cell(B.load(mid), (tx, ty), pad=110))

    if a.two_phase:
        dx, dy = FACE[a.facing]
        dev.drag_dd(tx, ty, tx + dx * 120, ty + dy * 120, 700)
        print(f"stage2 push {a.facing} 120px")
        time.sleep(1.0)

    dev.capture_png(a.out)
    print("saved:", a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
