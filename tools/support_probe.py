"""扫一遍助战界面的职业页签，报告哪一页有候选干员。"""
import sys
import time

import numpy as np

sys.path.insert(0, r"D:\卫戍协议伴侣")
from core.device import Device  # noqa: E402

TAB_X = 125
TAB_Y = [197, 293, 417, 533, 630, 725, 822, 917, 1010]
BOX = (120, 80, 1900, 1020)


def dark_frac(img):
    x0, y0, x1, y1 = BOX
    reg = img[y0:y1, x0:x1]
    if reg.ndim == 3:
        lum = reg[:, :, :3].mean(axis=2)
    else:
        lum = reg
    return float((lum < 90).mean())


def main():
    dev = Device()
    for i, y in enumerate(TAB_Y, 1):
        dev.tap(TAB_X, y)
        time.sleep(0.9)
        img, _meta = dev.capture_rgb()
        print(f"tab{i:02d} y={y} dark={dark_frac(img):.3f}")


if __name__ == "__main__":
    main()
