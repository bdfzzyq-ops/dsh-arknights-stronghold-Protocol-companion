"""evdev 单进程注入器（按住/滑动/松手 一条流）。

为什么不用 sendevent：每个 sendevent 都会 open/close 一次 /dev/input/event4，
两次事件之间设备句柄断开，游戏拿到的是碎点，识别不出"一条手指轨迹"。
这里把整条手势预编译成二进制事件流，写进一个 shell 脚本，脚本里只 open 一次
设备（exec 3>/dev/input/event4），按 4~8ms 的节奏连续 printf，最后 close。

用法：
  python tools/evinject.py --down 1380 820 --to 830 600 --hold 600 --ms 6 --dry
  python tools/evinject.py --down 1380 820 --to 830 600 --hold 600 --ms 6
"""
from __future__ import annotations

import argparse
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ADB = r"D:\Program Files\Netease\MuMu\nx_device\15.0\shell\adb.exe"
SERIAL = "127.0.0.1:16384"
DEV_H = 1080  # 屏高；设备 X 轴是"屏幕 Y 反过来"
DEV = "/dev/input/event4"

EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
ABS_MT_SLOT, ABS_MT_POSITION_X, ABS_MT_POSITION_Y = 0x2F, 0x35, 0x36
ABS_MT_TRACKING_ID = 0x39
SYN_REPORT = 0


def ev(kind: int, code: int, value: int) -> bytes:
    """64 位 Android 的 struct input_event：16 字节 timeval + 2+2+4。"""
    return struct.pack("<qqHHi", 0, 0, kind, code, value)


def dev_xy(x: int, y: int) -> tuple[int, int]:
    """MuMu/Xiaomi 触摸板是竖屏坐标：dev_x=screen_y, dev_y=screen_x。"""
    return y, x


def seq_down(x: int, y: int) -> bytes:
    dx, dy = dev_xy(x, y)
    return b"".join([
        ev(EV_ABS, ABS_MT_SLOT, 1),
        ev(EV_ABS, ABS_MT_TRACKING_ID, 1),
        ev(EV_ABS, ABS_MT_POSITION_X, dx),
        ev(EV_ABS, ABS_MT_POSITION_Y, dy),
        ev(EV_SYN, SYN_REPORT, 0),
    ])


def seq_move(x: int, y: int) -> bytes:
    dx, dy = dev_xy(x, y)
    return b"".join([
        ev(EV_ABS, ABS_MT_POSITION_X, dx),
        ev(EV_SYN, SYN_REPORT, 0),
        ev(EV_ABS, ABS_MT_POSITION_Y, dy),
        ev(EV_SYN, SYN_REPORT, 0),
    ])


def seq_up(x: int, y: int) -> bytes:
    dx, dy = dev_xy(x, y)
    return b"".join([
        ev(EV_ABS, ABS_MT_POSITION_X, dx),
        ev(EV_SYN, SYN_REPORT, 0),
        ev(EV_ABS, ABS_MT_POSITION_Y, dy),
        ev(EV_SYN, SYN_REPORT, 0),
        ev(EV_ABS, ABS_MT_TRACKING_ID, -1),
        ev(EV_SYN, SYN_REPORT, 0),
    ])


def octal(blob: bytes) -> str:
    return "".join("\\%03o" % b for b in blob)


def build(x0: int, y0: int, x1: int, y1: int, hold_ms: int, ms: int,
          steps: int, dev: str = DEV) -> str:
    """生成一段 sh：open 设备一次，连续写完整条手势。"""
    lines = ["#!/system/bin/sh", f"exec 3>{dev}"]
    lines.append("printf '" + octal(seq_down(x0, y0)) + "' >&3")
    # 按住：原地补点，保持流不断
    reps = max(1, hold_ms // max(ms, 1) // 4)
    for _ in range(reps):
        lines.append("sleep 0.004")
        lines.append("printf '" + octal(seq_move(x0, y0)) + "' >&3")
    lines.append("sleep 0.004")
    for i in range(1, steps + 1):
        x = int(x0 + (x1 - x0) * i / steps)
        y = int(y0 + (y1 - y0) * i / steps)
        lines.append(f"sleep {ms/1000.0:.3f}")
        lines.append("printf '" + octal(seq_move(x, y)) + "' >&3")
    lines.append("sleep 0.004")
    lines.append("printf '" + octal(seq_up(x1, y1)) + "' >&3")
    lines.append("exec 3>&-")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--down", nargs=2, type=int, required=True, metavar=("X", "Y"),
                    help="按下点（屏幕坐标 1920x1080）")
    ap.add_argument("--to", nargs=2, type=int, required=True, metavar=("X", "Y"),
                    help="抬手指的点")
    ap.add_argument("--hold", type=int, default=600, help="按下后原地保持的毫秒数")
    ap.add_argument("--ms", type=int, default=6, help="滑动时每步间隔毫秒（真实是 4~8）")
    ap.add_argument("--steps", type=int, default=40, help="滑动插值步数")
    ap.add_argument("--dev", default=DEV)
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)

    script = build(a.down[0], a.down[1], a.to[0], a.to[1], a.hold, a.ms, a.steps, a.dev)
    if a.dry:
        print(script[:1200])
        print(f"... 共 {script.count('printf')} 条 printf，{len(script)} 字节")
        return 0

    tmp = Path(tempfile.gettempdir()) / "evinject.sh"
    tmp.write_text(script, encoding="utf-8", newline="\n")
    r = subprocess.run([ADB, "-s", SERIAL, "push", str(tmp), "/data/local/tmp/evinject.sh"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr.strip() or r.stdout.strip(), file=sys.stderr)
        return r.returncode
    r = subprocess.run([ADB, "-s", SERIAL, "shell", "sh", "/data/local/tmp/evinject.sh"],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        print(r.stderr.strip() or r.stdout.strip(), file=sys.stderr)
        return r.returncode
    print(f"injected: ({a.down[0]},{a.down[1]}) -> ({a.to[0]},{a.to[1]}) "
          f"hold={a.hold}ms step={a.ms}ms printf={script.count('printf')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
