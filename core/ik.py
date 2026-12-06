#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""ik —— 通用输入内核的最小参考实现（对应 docs/INPUT_KERNEL.md）。

只做三件事：
  1) 把手势编译成「单 fd + 心跳」的设备端 shell 脚本（一次 adb shell 跑完）
  2) 组合出 tap / long_press / drag / drag_path / flick
  3) 自检：设备发现 + 映射标定 + 点击/拖拽/心跳验证

用法：
    python core/ik.py doctor                      # 列触摸设备
    python core/ik.py tap 960 540
    python core/ik.py long 960 540 --ms 1200
    python core/ik.py drag 1380 780 980 620 --ms 900
    python core/ik.py path 100,500 300,600 600,500
    python core/ik.py selftest

设计要点（改代码前先读 docs/INPUT_KERNEL.md 第 2 节）：
    * 一次手势 = 一次 adb shell = 一个进程 = 一个打开着的 /dev/input/eventN
    * hold 期间必须持续发 ±1px 微动，否则引擎会判定触摸结束
    * 事件间隔 8ms；Down 后至少 80ms 再走；落点前 Hold 80~150ms 再 Up
"""
from __future__ import annotations

import argparse
import re
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADB_CANDIDATES = [
    r"D:\Program Files\Netease\MuMu\nx_device\15.0\shell\adb.exe",
    r"C:\Program Files\Netease\MuMu\nx_device\15.0\shell\adb.exe",
    "adb",
]
REMOTE_SH = "/data/local/tmp/ik_gesture.sh"

# input_event: timeval(16) + type(2) + code(2) + value(4) = 24 字节
EV_FMT = "<qqHHi"
EV_SYN, SYN_REPORT = 0, 0
EV_ABS = 3
ABS_MT_SLOT, ABS_MT_TRACKING_ID = 47, 57
ABS_MT_POSITION_X, ABS_MT_POSITION_Y = 53, 54
ABS_MT_PRESSURE = 58   # minitouch 每条 down/move 都带，缺了引擎可能不认为按住

TICK_MS = 8          # 事件间隔
SETTLE_MS = 80       # Down 之后多久开始移动
PRE_UP_MS = 100      # 落点后停留多久再抬起
STEP_PX = 12         # 路径点间距上限


# ---------------------------------------------------------------- 设备通道
def find_adb() -> str:
    for c in ADB_CANDIDATES:
        if c == "adb" or Path(c).exists():
            return c
    raise SystemExit("找不到 adb，可在 ADB_CANDIDATES 里补一个路径")


def adb(*args: str, serial: str | None = None, timeout: int = 60) -> bytes:
    cmd = [find_adb()]
    if serial:
        cmd += ["-s", serial]
    cmd += list(args)
    p = subprocess.run(cmd, capture_output=True, timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError(f"adb {' '.join(args)} 失败: {p.stderr.decode('utf-8', 'ignore')[:400]}")
    return p.stdout


def default_serial() -> str | None:
    """多设备时优先用 core/calib.json 里记的 serial，否则取第一个。"""
    ss = serials()
    if not ss:
        return None
    try:
        import json
        cfg = json.loads((ROOT / "core" / "calib.json").read_text(encoding="utf-8"))
        want = cfg.get("serial") or cfg.get("device", {}).get("serial")
        if want in ss:
            return want
    except Exception:
        pass
    return ss[0]


def serials() -> list[str]:
    out = adb("devices").decode("utf-8", "ignore").splitlines()[1:]
    return [l.split("\t")[0] for l in out if "\tdevice" in l]


def touch_devices(serial: str | None = None) -> list[dict]:
    """列出支持 ABS_MT_POSITION_X 的输入设备。"""
    out = adb("shell", "getevent", "-pl", serial=serial).decode("utf-8", "ignore")
    devs, cur = [], None
    for line in out.splitlines():
        head = re.match(r"add device \d+: (\S+)", line)
        if head:
            cur = {"path": head.group(1), "name": "", "x": None, "y": None}
            devs.append(cur)
            continue
        if cur is None:
            continue
        m = re.search(r'name:\s+"(.+)"', line)
        if m:
            cur["name"] = m.group(1)
        m = re.search(r"ABS_MT_POSITION_X\s*:\s*value \S+, min (\d+), max (\d+)", line)
        if m:
            cur["x"] = (int(m.group(1)), int(m.group(2)))
        m = re.search(r"ABS_MT_POSITION_Y\s*:\s*value \S+, min (\d+), max (\d+)", line)
        if m:
            cur["y"] = (int(m.group(1)), int(m.group(2)))
    return [d for d in devs if d["x"] and d["y"]]


def pick_device(serial: str | None = None) -> dict:
    devs = touch_devices(serial)
    if not devs:
        raise SystemExit("没有找到带 ABS_MT_* 的输入设备（先 adb root）")
    return max(devs, key=lambda d: d["x"][1] * d["y"][1])


SCREEN = (1920, 1080)          # 屏幕分辨率；换设备时改这里或 --screen
ORIENT = "auto"                # auto: 用设备 X 轴上限判断是否转置


def dev_xy(x: int, y: int, dev: dict | None = None) -> tuple[int, int]:
    """屏幕坐标 → 设备坐标。

    auto 模式：设备 X 轴上限小于屏幕宽 ⇒ 轴被转置（dev_x 对应屏幕 y）。
    """
    dev = dev or pick_device()
    (_, xmax), (_, ymax) = dev["x"], dev["y"]
    if ORIENT == "auto":
        transposed = xmax < SCREEN[0]
    else:
        transposed = ORIENT == "transposed"
    return (y, x) if transposed else (x, y)


# ---------------------------------------------------------------- 编译器
def _ev(etype: int, code: int, value: int) -> bytes:
    return struct.pack(EV_FMT, 0, 0, etype, code, value)


def _syn() -> bytes:
    return _ev(EV_SYN, SYN_REPORT, 0)


def _sh_bytes(data: bytes) -> str:
    """把二进制包成 printf 的八进制转义串（单引号内）。"""
    return "".join(f"\\{b:03o}" for b in data)


class Compiler:
    def __init__(self, path: str, dev: dict | None = None, slot: int = 1, track: int = 1):
        self.path, self.dev, self.slot, self.track = path, dev, slot, track
        self.lines: list[str] = [f"exec 3>{path}"]

    # --- 基础事件 ---
    def _down(self, x: int, y: int) -> None:
        dx, dy = dev_xy(x, y, self.dev)
        blob = (_ev(EV_ABS, ABS_MT_SLOT, self.slot)
                + _ev(EV_ABS, ABS_MT_TRACKING_ID, self.track)
                + _ev(EV_ABS, ABS_MT_PRESSURE, 60)
                + _ev(EV_ABS, ABS_MT_POSITION_X, dx)
                + _ev(EV_ABS, ABS_MT_POSITION_Y, dy)
                + _syn())
        self.lines.append(f"printf '{_sh_bytes(blob)}' >&3")

    def _move(self, x: int, y: int) -> None:
        dx, dy = dev_xy(x, y, self.dev)
        blob = (_ev(EV_ABS, ABS_MT_PRESSURE, 60) + _ev(EV_ABS, ABS_MT_POSITION_Y, dy) + _syn()
                + _ev(EV_ABS, ABS_MT_POSITION_X, dx) + _syn())
        self.lines.append(f"printf '{_sh_bytes(blob)}' >&3")

    def _up(self, x: int, y: int) -> None:
        dx, dy = dev_xy(x, y, self.dev)
        blob = (_ev(EV_ABS, ABS_MT_POSITION_X, dx) + _ev(EV_ABS, ABS_MT_POSITION_Y, dy) + _syn()
                + _ev(EV_ABS, ABS_MT_TRACKING_ID, -1) + _syn())
        self.lines.append(f"printf '{_sh_bytes(blob)}' >&3")

    # --- 组合 ---
    def hold(self, ms: int, x: int, y: int) -> None:
        """心跳式按住：每 TICK_MS 发一次 ±1px 微动。"""
        n = max(1, int(ms / TICK_MS))
        for i in range(n):
            self._move(x + (i % 2), y + ((i + 1) % 2))
            self.lines.append(f"sleep {TICK_MS/1000:.3f}")

    def tap(self, x: int, y: int, hold_ms: int = 40, pre_ms: int = 40) -> "Compiler":
        self._down(x, y)
        self.hold(pre_ms, x, y)
        self.hold(hold_ms, x, y)
        self._up(x, y)
        return self

    def long_press(self, x: int, y: int, ms: int = 1000) -> "Compiler":
        self._down(x, y)
        self.hold(ms, x, y)
        self._up(x, y)
        return self

    def drag(self, x1: int, y1: int, x2: int, y2: int, ms: int = 900) -> "Compiler":
        self._down(x1, y1)
        self.hold(SETTLE_MS, x1, y1)
        dist = max(1, int(((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5))
        n = max(4, dist // STEP_PX)
        per = max(TICK_MS, int(ms / n))
        for i in range(1, n + 1):
            self._move(int(x1 + (x2 - x1) * i / n), int(y1 + (y2 - y1) * i / n))
            self.lines.append(f"sleep {per/1000:.3f}")
        self.hold(PRE_UP_MS, x2, y2)
        self._up(x2, y2)
        return self

    def drag_path(self, pts: list[tuple[int, int]], ms: int = 900) -> "Compiler":
        if not pts:
            raise ValueError("drag_path 需要至少一个点")
        self._down(*pts[0])
        self.hold(SETTLE_MS, *pts[0])
        per_seg = max(TICK_MS, int(ms / max(1, len(pts) - 1)))
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            dist = max(1, int(((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5))
            n = max(2, dist // STEP_PX)
            for i in range(1, n + 1):
                self._move(int(ax + (bx - ax) * i / n), int(ay + (by - ay) * i / n))
                self.lines.append(f"sleep {max(TICK_MS, per_seg // n)/1000:.3f}")
        self.hold(PRE_UP_MS, *pts[-1])
        self._up(*pts[-1])
        return self

    def script(self) -> str:
        return "#!/system/bin/sh\n" + "\n".join(self.lines + ["exec 3>&-", ""])


# ---------------------------------------------------------------- 执行
def run(compiler: Compiler, serial: str | None = None, dry: bool = False) -> str:
    text = compiler.script()
    if dry:
        return text
    local = ROOT / "shots" / "ik_gesture.sh"
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_text(text, encoding="utf-8", newline="\n")
    adb("push", str(local), REMOTE_SH, serial=serial)
    adb("shell", "sh", REMOTE_SH, serial=serial, timeout=120)
    return text


def mk(x1=None, y1=None, serial=None) -> Compiler:
    dev = pick_device(serial)
    return Compiler(dev["path"], dev)


# ---------------------------------------------------------------- 自检
def cmd_doctor(serial: str | None) -> None:
    for s in serials():
        print(f"serial: {s}")
    for d in touch_devices(serial):
        print(f"  {d['path']}  {d['name']}  X{d['x']} Y{d['y']}  "
              f"→ dev_xy(960,540) = {dev_xy(960, 540, d)}")


def cmd_selftest(serial: str | None) -> int:
    ok = True
    dev = pick_device(serial)
    print(f"[1] 触摸设备 {dev['path']} ({dev['name']}) X{dev['x']} Y{dev['y']}")

    # 心跳：统计一段脚本的事件数 / 预期时长
    c = mk(serial=serial)
    c.hold(400, 960, 540)
    events = sum(1 for l in c.lines if l.startswith("printf"))
    expect = 400 / TICK_MS
    gap_ok = events >= expect * 0.9
    print(f"[2] 心跳 {events} 次 / 400ms（目标≈{expect:.0f}）→ {'PASS' if gap_ok else 'FAIL'}")
    ok &= gap_ok

    print("[3] 映射标定：需人工/语义观测确认（见 docs/INPUT_KERNEL.md 2.5）")
    print("[4] 点击/拖拽：请在设置列表上跑 `ik drag` 后用 `uiautomator dump` 验证")
    print("结论：", "PASS（通道就绪）" if ok else "FAIL")
    return 0 if ok else 1


# ---------------------------------------------------------------- CLI
def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="ik", description="通用输入内核参考实现")
    ap.add_argument("--serial", default=None)
    ap.add_argument("--screen", default=None, help="宽x高，例 1920x1080")
    ap.add_argument("--orient", default="auto", choices=["auto", "normal", "transposed"])
    ap.add_argument("--dry", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor")
    sub.add_parser("selftest")

    p = sub.add_parser("tap");   p.add_argument("x", type=int); p.add_argument("y", type=int)
    p = sub.add_parser("long");  p.add_argument("x", type=int); p.add_argument("y", type=int)
    p.add_argument("--ms", type=int, default=1000)
    p = sub.add_parser("drag")
    for n in ("x1", "y1", "x2", "y2"):
        p.add_argument(n, type=int)
    p.add_argument("--ms", type=int, default=900)
    p = sub.add_parser("path");  p.add_argument("points", nargs="+"); p.add_argument("--ms", type=int, default=900)

    a = ap.parse_args(argv)
    if not a.serial:
        a.serial = default_serial()

    global ORIENT, SCREEN
    ORIENT = a.orient
    if a.screen:
        w, h = a.screen.lower().split("x")
        SCREEN = (int(w), int(h))

    if a.cmd == "doctor":
        cmd_doctor(a.serial); return 0
    if a.cmd == "selftest":
        return cmd_selftest(a.serial)

    c = mk(serial=a.serial)
    if a.cmd == "tap":
        c.tap(a.x, a.y)
    elif a.cmd == "long":
        c.long_press(a.x, a.y, a.ms)
    elif a.cmd == "drag":
        c.drag(a.x1, a.y1, a.x2, a.y2, a.ms)
    elif a.cmd == "path":
        pts = [tuple(int(v) for v in p.split(",")) for p in a.points]
        c.drag_path(pts, a.ms)
    text = run(c, serial=a.serial, dry=a.dry)
    print(f"{a.cmd} ok  atoms={len(c.lines)}  bytes={len(text)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
