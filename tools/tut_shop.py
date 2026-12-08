"""把商店收起并回报尺度：用于核对「收起后是否回到标定尺度」。

用法: python tools/tut_shop.py [--shot shots/tut_closed.png]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.device import Device
from core import battle as B
from core import screens
from PIL import Image
import numpy as np


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shot", default="shots/tut_closed.png")
    a = ap.parse_args()

    dev = Device()
    print("serial:", dev.serial)
    st = B.ensure_shop_closed(dev)
    print("shop:", st)
    dev.capture_png(a.shot)
    img = np.asarray(Image.open(a.shot).convert("RGB"))
    print("shop_state:", screens.shop_state(img))
    print("check_scale:", B.check_scale(a.shot))
    print("gate_cell:", B.gate_cell(img))
    print("saved:", a.shot)


if __name__ == "__main__":
    main()
