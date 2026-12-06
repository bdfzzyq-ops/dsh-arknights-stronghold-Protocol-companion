"""录一次「人肉示范」：同时收 (a) 触摸原始事件 (b) 定时截图。

用法:
    python tools/learn_gesture.py demo1 40
会在 shots/demo-demo1/ 下产生:
    touch.log   getevent -lt /dev/input/event4 的原始输出
    f000.png …  每 0.4s 一帧
跑完把 touch.log 里的 ABS_MT_POSITION_X/Y + BTN_TOUCH 解析成手势轨迹。
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core.device import Device  # noqa: E402

ADB = r"D:\leidian\LDPlayer14\adb.exe"
SERIAL = "127.0.0.1:5555"
TOUCH_DEV = "/dev/input/event4"


def main() -> None:
    tag = sys.argv[1] if len(sys.argv) > 1 else "demo"
    dur = float(sys.argv[2]) if len(sys.argv) > 2 else 40.0
    out = os.path.join(ROOT, "shots", f"demo-{tag}")
    os.makedirs(out, exist_ok=True)
    log_path = os.path.join(out, "touch.log")

    log_f = open(log_path, "w", encoding="utf-8", errors="ignore")

    def reader() -> None:
        p = subprocess.Popen(
            [ADB, "-s", SERIAL, "shell", "getevent", "-lt", TOUCH_DEV],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="ignore",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            for line in p.stdout:  # type: ignore[union-attr]
                log_f.write(line)
                log_f.flush()
        finally:
            p.kill()

    t = threading.Thread(target=reader, daemon=True)
    t.start()

    dev = Device()
    t0 = time.time()
    i = 0
    while time.time() - t0 < dur:
        try:
            dev.capture_png(os.path.join(out, f"f{i:03d}.png"))
        except Exception as exc:  # 截图偶发超时，跳过
            print("capture fail:", exc)
        i += 1
        time.sleep(0.35)
    time.sleep(0.4)
    log_f.close()
    print(f"frames={i} log={log_path}")


if __name__ == "__main__":
    main()
