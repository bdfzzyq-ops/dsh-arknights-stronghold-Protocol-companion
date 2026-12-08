"""一次性诊断脚本：对比商店开/关两种状态下 shop_open.png 与 shop_closed.png 的匹配分，确认判据阈值。"""
# -*- coding: utf-8 -*-
"""临时：诊断商店状态判据（band 暗色占比 vs 两个模板各自 ncc）。用完可删。"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from core import screens  # noqa: E402

png = sys.argv[1]
img = np.asarray(Image.open(png).convert("RGB"), dtype=np.uint8)
g = img.astype(np.float64).mean(axis=2)
h = g.shape[0]
for lo, hi in ((0.62, 0.86), (0.66, 0.84), (0.70, 0.88)):
    b = g[int(h * lo):int(h * hi)]
    print(f"band {lo}-{hi}: frac<95={float((b < 95).mean()):.3f}")

x, y = screens.SHOP_BTN
x0, y0, x1, y1 = x - 40, y - 44, x + 40, y + 44
win = np.asarray(Image.fromarray(img).convert("L"), dtype=np.float64)[y0:y1, x0:x1]
print("win shape", win.shape)
for k, t in screens._shop_templates().items():
    if t.shape != win.shape:
        print(f"  {k}: 模板尺寸 {t.shape} != {win.shape}，跳过")
        continue
    print(f"  {k}: ncc={float(screens.ncc(win, t)[0]):.3f}")
print("shop_state ->", screens.shop_state(img))
print("band ->", screens._shop_state_band(img))
