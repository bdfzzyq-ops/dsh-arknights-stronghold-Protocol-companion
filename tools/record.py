"""录课：你正常玩，我在旁边看。

每秒截一张图（附带可选的手指事件），存成一个带时间轴的目录，事后再逐帧读，
就能把你点过的地方、走过的流程全部还原成坐标和步骤。

用法：
  python tools/record.py --seconds 120                 # 录 2 分钟，每秒 1 张
  python tools/record.py --seconds 300 --interval 1.5 --touch
  python tools/record.py --seconds 0                   # 一直录到 Ctrl+C

产出：
  shots/session-YYYYmmdd-HHMMSS/
    0001.png 0002.png ...      截图（原分辨率 1920x1080）
    index.jsonl                每行 {t, file, mean, capture_ms}
    touch.log                  （--touch 时）原始 getevent 输出，事后解析手指坐标
    README.txt                 本次会话的说明

--touch 说明：抓取的是 adb getevent 的原始输出，里面 ABS_MT_POSITION_X/Y 就是手指坐标
（雷电一般是 0..1919 / 0..1079，和截图同尺度）。解析脚本见 tools/parse_touch.py。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from core import vision  # noqa: E402
from core.device import Device  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=120.0, help="0 = 一直录")
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--touch", action="store_true", help="同时抓手指事件")
    ap.add_argument("--serial", default=None)
    args = ap.parse_args(argv)

    d = Device(serial=args.serial)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = ROOT / "shots" / f"session-{stamp}"
    out.mkdir(parents=True, exist_ok=True)

    touch_proc = None
    if args.touch:
        touch_proc = subprocess.Popen(
            [d.adb, "-s", d.serial, "shell", "getevent", "-lt"],
            stdout=open(out / "touch.log", "w", encoding="utf-8", errors="replace"),
            stderr=subprocess.STDOUT,
        )

    (out / "README.txt").write_text(
        f"录课会话 {stamp}\n间隔 {args.interval}s  时长 {'一直' if args.seconds == 0 else args.seconds}\n"
        f"分辨率 {d.size()}\n触摸记录 {'开' if args.touch else '关'}\n",
        encoding="utf-8",
    )

    t0 = time.time()
    i = 0
    try:
        while True:
            if args.seconds and time.time() - t0 > args.seconds:
                break
            rgb, meta = d.capture_rgb()
            i += 1
            name = f"{i:04d}.png"
            vision.save_rgb(rgb, out / name)
            rec = {
                "t": round(time.time() - t0, 2),
                "file": name,
                "mean": round(float(rgb.mean()), 1),
                "capture_ms": round(meta["ms"]),
            }
            with open(out / "index.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            print(json.dumps(rec, ensure_ascii=False), flush=True)
            time.sleep(max(0.0, args.interval - meta["ms"] / 1000.0))
    except KeyboardInterrupt:
        print("stopped", flush=True)
    finally:
        if touch_proc:
            touch_proc.terminate()

    print(json.dumps({"dir": str(out), "frames": i}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
