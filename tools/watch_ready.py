"""盯着模拟器，等"加载界面"过去。

背景：明日方舟首次启动要下 14322MB 资源，界面几乎全黑只有一行进度条。
这个脚本用"亮度"判断它是否已经离开加载界面（登录/开始界面会亮起来），
不依赖任何模板，也不需要先标定。

用法：
  python tools/watch_ready.py                 # 默认：每 15s 看一次，最多盯 45 分钟
  python tools/watch_ready.py --interval 10 --timeout 1800

退出码 0 = 界面变了（继续干活）；1 = 超时（还在加载）
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from core import vision  # noqa: E402
from core.device import Device  # noqa: E402

DARK_MEAN = 30.0  # 加载界面整屏可能很暗，也可能亮（有立绘），所以亮度只做辅助
BRIGHT_HITS = 2  # 连续几次变亮才算数，防闪烁误判
LABEL_TPL = ROOT / "assets" / "templates" / "loading-label.png"
LABEL_THRESHOLD = 0.85


def frame_stats(rgb: np.ndarray) -> dict:
    g = rgb.mean(axis=2)
    return {
        "mean": round(float(g.mean()), 1),
        "p95": int(np.percentile(g, 95)),
        "bright_ratio": round(float((g > 90).mean()), 3),
    }


def still_loading(rgb: np.ndarray) -> tuple[bool, float]:
    """底部"正在释放神经质"那行字还在 = 还在下载。这比亮度可靠：
    实测加载界面也常显示立绘（亮度 84），光看亮度会误判。"""
    if not LABEL_TPL.exists():
        return (rgb.mean() < DARK_MEAN, 0.0)
    tpl = vision.load_rgb(LABEL_TPL)
    hits = vision.match(rgb, tpl, LABEL_THRESHOLD)
    score = max((h["score"] for h in hits), default=0.0)
    return (score >= LABEL_THRESHOLD, round(float(score), 3))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=float, default=15.0)
    ap.add_argument("--timeout", type=float, default=2700.0)
    ap.add_argument("--serial", default=None)
    args = ap.parse_args(argv)

    d = Device(serial=args.serial)
    t0 = time.time()
    hits = 0
    last = None
    while time.time() - t0 < args.timeout:
        rgb, meta = d.capture_rgb()
        st = frame_stats(rgb)
        loading, score = still_loading(rgb)
        st["loading_label"] = score
        st["t"] = round(time.time() - t0, 1)
        st["capture_ms"] = round(meta["ms"])
        print(json.dumps(st, ensure_ascii=False), flush=True)
        last = st
        if not loading:
            hits += 1
            if hits >= BRIGHT_HITS:
                Path(ROOT / "shots" / "ready.png").parent.mkdir(exist_ok=True)
                d.capture_png(ROOT / "shots" / "ready.png")
                print(json.dumps({"ready": True, "shot": str(ROOT / "shots" / "ready.png"), **st}, ensure_ascii=False))
                return 0
        else:
            hits = 0
        time.sleep(args.interval)

    print(json.dumps({"ready": False, "timeout": True, "last": last}, ensure_ascii=False))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
