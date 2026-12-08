"""助战刷取：点「去借用」进职业页，逐个职业页签连按更新列表，出卡就点卡借入。

用法：python tools/support_farm.py 1225 1742 ...（参数是「去借用」按钮的全分辨率 x，y 固定 882）
"""
import sys
import time

import numpy as np

sys.path.insert(0, r"D:\卫戍协议伴侣")
from core.device import Device  # noqa: E402

REFRESH = (1777, 66)
TAB_X = 125
TAB_Y = [197, 293, 417, 533, 630, 725, 822, 917, 1010]
CARD_BOX = (200, 200, 380, 950)
CARD_TAP = (283, 592)
ENTRY_Y = 882
PER_TAB = 45


def card_dark(img):
    x0, y0, x1, y1 = CARD_BOX
    reg = img[y0:y1, x0:x1]
    lum = reg[:, :, :3].mean(axis=2)
    return float((lum < 120).mean())


def counter_sig(img):
    """顶部「已借用 n/30」区域的灰度指纹，用于判断计数是否变化。"""
    reg = img[10:100, 1500:1900, :3].mean(axis=2)
    return float(reg.mean())


def farm_one(dev, entry_x, tag, pin_tab=0, entry_y=ENTRY_Y):
    before, _ = dev.capture_rgb()
    sig0 = counter_sig(before)
    dev.tap(entry_x, entry_y)
    time.sleep(1.5)
    if pin_tab < 0:
        tabs = [(0, None)]
    elif pin_tab:
        tabs = [(pin_tab, TAB_Y[pin_tab - 1])]
    else:
        tabs = list(enumerate(TAB_Y, 1))
    for tab_i, tab_y in tabs:
        if tab_y:
            dev.tap(TAB_X, tab_y)
            time.sleep(0.6)
        for i in range(PER_TAB):
            dev.tap(*REFRESH)
            time.sleep(0.45)
            if (i + 1) % 3:
                continue
            img, _ = dev.capture_rgb()
            frac = card_dark(img)
            if frac > 0.30:
                dev.tap(*CARD_TAP)
                time.sleep(1.5)
                after, _ = dev.capture_rgb()
                delta = abs(counter_sig(after) - sig0)
                if delta > 0.15:
                    print(f"{tag} x={entry_x} tab={tab_i} refresh={i + 1} card={frac:.2f} 计数变化={delta:.2f} OK", flush=True)
                    return True
                dev.back()
                time.sleep(1.2)
                print(f"{tag} x={entry_x} tab={tab_i} refresh={i + 1} 点了但计数没动，换页签", flush=True)
    dev.back()
    time.sleep(1.2)
    print(f"{tag} x={entry_x} 全职业未刷到", flush=True)
    return False


def main():
    args = sys.argv[1:]
    pin = 0
    ey = ENTRY_Y
    xs = []
    for a in args:
        if a.startswith("--tab="):
            pin = int(a.split("=", 1)[1])
        elif a.startswith("--y="):
            ey = int(a.split("=", 1)[1])
        else:
            xs.append(a)
    dev = Device()
    hit = 0
    for x in xs:
        if farm_one(dev, int(x), f"borrow(tab{pin or 'all'})", pin, ey):
            hit += 1
    print(f"done hit={hit}/{len(xs)}", flush=True)


if __name__ == "__main__":
    main()
