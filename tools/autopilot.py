"""自动打卫戍协议：开商店 → 双击买卡 → place() 上场 → 准备就绪 → 确认。

用法：python tools/autopilot.py [轮数]
"""
import sys
import time

sys.path.insert(0, r"D:\卫戍协议伴侣")
from core.device import Device  # noqa: E402
from core import battle  # noqa: E402

SERIAL = "127.0.0.1:16384"
CARD_X = [430, 700, 990, 1290]
CARD_Y = 880
OPEN_SHOP = (1750, 988)
READY = (1738, 170)
CONFIRM = (1288, 733)
CELLS = [(5, 4), (6, 4), (7, 4), (5, 5), (6, 5), (7, 5), (8, 4), (9, 4), (4, 5)]
ROUND_WAIT = 24


def main():
    loops = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    dev = Device(SERIAL)
    for n in range(loops):
        dev.tap(*OPEN_SHOP)
        time.sleep(1.2)
        for i, x in enumerate(CARD_X):
            dev.tap(x, CARD_Y)
            time.sleep(0.12)
            dev.tap(x, CARD_Y)
            time.sleep(0.45)
            k, j = CELLS[(n * 4 + i) % len(CELLS)]
            try:
                r = battle.place(dev, k, j, layer="ground", slot="auto", facing="right")
                print(f"place k={k} j={j} -> {r.get('placed')}", flush=True)
            except Exception as exc:
                print(f"place k={k} j={j} err {exc}", flush=True)
        dev.tap(*READY)
        time.sleep(1.0)
        dev.tap(*CONFIRM)
        time.sleep(ROUND_WAIT)
        print(f"loop {n + 1}/{loops} done", flush=True)


if __name__ == "__main__":
    main()
