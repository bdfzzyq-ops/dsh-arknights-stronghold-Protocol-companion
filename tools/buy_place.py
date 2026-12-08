"""买指定卡再上场：python tools/buy_place.py x1:k,j x2:k,j ..."""
import sys
import time

sys.path.insert(0, r"D:\卫戍协议伴侣")
from core.device import Device  # noqa: E402
from core import battle  # noqa: E402

CARD_Y = 880


def main():
    dev = Device("127.0.0.1:16384")
    for arg in sys.argv[1:]:
        xs, cell = arg.split(":")
        x = int(xs)
        k, j = (int(v) for v in cell.split(","))
        dev.tap(x, CARD_Y)
        time.sleep(0.4)
        dev.tap(x, CARD_Y)
        time.sleep(1.0)
        try:
            r = battle.place(dev, k, j, layer="ground", slot="auto", facing="right")
            print(f"x={x} -> ({k},{j}) on_tile={r.get('on_tile')} "
                  f"px={r['landing']['px']:.0f} dy={r['landing']['dy']:.0f}", flush=True)
        except Exception as exc:
            print(f"x={x} -> ({k},{j}) err {exc}", flush=True)


if __name__ == "__main__":
    main()
