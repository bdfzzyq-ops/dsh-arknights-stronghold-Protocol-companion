"""按 on_tile 判据连续上场，直到整备区空或尝试次数用尽。"""
import sys

sys.path.insert(0, r"D:\卫戍协议伴侣")
from core.device import Device  # noqa: E402
from core import battle  # noqa: E402

CELLS = [(5, 4), (4, 4), (3, 4), (8, 4), (9, 4), (5, 5), (4, 5), (7, 5), (6, 4), (7, 4)]


def main():
    dev = Device("127.0.0.1:16384")
    for k, j in CELLS:
        try:
            r = battle.place(dev, k, j, layer="ground", slot="auto", facing="right")
        except Exception as exc:
            print(f"({k},{j}) skip: {exc}", flush=True)
            break
        print(f"({k},{j}) on_tile={r.get('on_tile')} placed={r.get('placed')} "
              f"px={r['landing']['px']:.0f} dy={r['landing']['dy']:.0f}", flush=True)


if __name__ == "__main__":
    main()
