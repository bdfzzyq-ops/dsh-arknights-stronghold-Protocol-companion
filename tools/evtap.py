"""evdev 直写触摸：绕过 Android input 命令，内核层注入，被 Unity/游戏正常识别。

为什么需要：明日方舟只认"真触摸流"——`input tap` 生效，但 `input motionevent` 链、
`input swipe`、宿主 SendInput 在 MuMu 上都被丢弃，导致"拿起→拖→松手"永远做不出来。
设备 /dev/input/event4 (Xiaomi Touchscreen) 的轴是竖屏的：X 0..1080、Y 0..1920，
要用 orient 指定如何把 1920x1080 的屏幕坐标转成设备坐标。

用法：
  python tools/evtap.py --x 1750 --y 900                # 点
  python tools/evtap.py --x 1050 --y 930 --to 700 330   # 拖
  python tools/evtap.py --x 1050 --y 930 --to 700 330 --hold 900 --steps 12
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ADB = r"D:\Program Files\Netease\MuMu\nx_device\15.0\shell\adb.exe"
SERIAL = "127.0.0.1:16384"
DEV = "/dev/input/event4"

# 屏幕 1920x1080 → 设备 1080x1920
ORIENTS = {
    "A": lambda x, y: (y, x),                 # dev_x=sy, dev_y=sx
    "B": lambda x, y: (1080 - y, x),          # 左右翻
    "C": lambda x, y: (y, 1920 - x),          # 上下翻
    "D": lambda x, y: (1080 - y, 1920 - x),
}

EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
SYN_REPORT = 0
BTN_TOUCH = 330
ABS_MT_SLOT, ABS_MT_TRACKING_ID, ABS_MT_POSITION_X, ABS_MT_POSITION_Y = 47, 57, 53, 54


def sev(kind: int, code: int, value: int, dev: str = DEV) -> str:
    return f"sendevent {dev} {kind} {code} {value}"


def build(x: int, y: int, to: tuple[int, int] | None, hold: int, steps: int,
          step_ms: int, orient: str, dev: str = DEV) -> str:
    conv = ORIENTS[orient]
    cmds: list[str] = []
    dx, dy = conv(x, y)
    cmds += [sev(EV_ABS, ABS_MT_SLOT, 0, dev), sev(EV_ABS, ABS_MT_TRACKING_ID, 1, dev),
             sev(EV_ABS, ABS_MT_POSITION_X, dx, dev), sev(EV_ABS, ABS_MT_POSITION_Y, dy, dev),
             sev(EV_KEY, BTN_TOUCH, 1, dev), sev(EV_SYN, SYN_REPORT, 0, dev)]
    if hold:
        cmds.append(f"sleep {hold / 1000:.3f}")
    if to:
        tx, ty = to
        for i in range(1, steps + 1):
            mx = int(x + (tx - x) * i / steps)
            my = int(y + (ty - y) * i / steps)
            ex, ey = conv(mx, my)
            cmds += [sev(EV_ABS, ABS_MT_POSITION_X, ex, dev), sev(EV_ABS, ABS_MT_POSITION_Y, ey, dev),
                     sev(EV_SYN, SYN_REPORT, 0, dev)]
            if step_ms:
                cmds.append(f"sleep {step_ms / 1000:.3f}")
    cmds += [sev(EV_KEY, BTN_TOUCH, 0, dev), sev(EV_ABS, ABS_MT_TRACKING_ID, -1, dev),
             sev(EV_SYN, SYN_REPORT, 0, dev)]
    return "; ".join(cmds)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="evtap", description="evdev 直写点击/拖拽")
    ap.add_argument("--x", type=int, required=True)
    ap.add_argument("--y", type=int, required=True)
    ap.add_argument("--to", type=int, nargs=2, metavar=("X2", "Y2"))
    ap.add_argument("--hold", type=int, default=80, help="按下后停留 ms（拖拽要 800+）")
    ap.add_argument("--steps", type=int, default=12)
    ap.add_argument("--step-ms", type=int, default=45)
    ap.add_argument("--orient", default="A", choices=sorted(ORIENTS))
    ap.add_argument("--dev", default=DEV)
    ap.add_argument("--phase", choices=["full", "down", "move", "up"], default="full",
                    help="拆开执行：down 按住不放，move 移动，up 抬手（用来看高亮/分步调试）")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    if a.phase != "full":
        conv = ORIENTS[a.orient]
        dx, dy = conv(a.x, a.y)
        if a.phase == "down":
            script = "; ".join([sev(EV_ABS, ABS_MT_SLOT, 0, a.dev), sev(EV_ABS, ABS_MT_TRACKING_ID, 1, a.dev),
                                 sev(EV_ABS, ABS_MT_POSITION_X, dx, a.dev), sev(EV_ABS, ABS_MT_POSITION_Y, dy, a.dev),
                                 sev(EV_KEY, BTN_TOUCH, 1, a.dev), sev(EV_SYN, SYN_REPORT, 0, a.dev)])
        elif a.phase == "move":
            script = "; ".join([sev(EV_ABS, ABS_MT_POSITION_X, dx, a.dev), sev(EV_ABS, ABS_MT_POSITION_Y, dy, a.dev),
                                 sev(EV_SYN, SYN_REPORT, 0, a.dev)])
        else:
            script = "; ".join([sev(EV_ABS, ABS_MT_POSITION_X, dx, a.dev), sev(EV_ABS, ABS_MT_POSITION_Y, dy, a.dev),
                                 sev(EV_KEY, BTN_TOUCH, 0, a.dev), sev(EV_ABS, ABS_MT_TRACKING_ID, -1, a.dev),
                                 sev(EV_SYN, SYN_REPORT, 0, a.dev)])
        if a.dry:
            print(script)
            return 0
        r = subprocess.run([ADB, "-s", SERIAL, "shell", script], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            print(r.stderr.strip() or r.stdout.strip(), file=sys.stderr)
            return r.returncode
        return 0

    script = build(a.x, a.y, tuple(a.to) if a.to else None, a.hold,
                   a.steps, a.step_ms, a.orient, a.dev)
    if a.dry:
        print(script[:400] + ("..." if len(script) > 400 else ""))
        return 0
    r = subprocess.run([ADB, "-s", SERIAL, "shell", script],
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        print(r.stderr.strip() or r.stdout.strip(), file=sys.stderr)
        return r.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
