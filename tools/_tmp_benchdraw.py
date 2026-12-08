"""一次性诊断脚本：在整备区那一排画格子序号，用来核对 bench_slots 的编号是否对得上屏幕。"""
# -*- coding: utf-8 -*-
"""临时：把 bench_units_px 找到的块画到截图上，方便人眼确认谁是谁。用完可删。"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from core import battle  # noqa: E402

png = Path(sys.argv[1])
out = Path(sys.argv[2])
img = Image.open(png).convert("RGB")
d = ImageDraw.Draw(img)
blobs = battle.bench_units_px(str(png), band=(700, 965))
print("blobs:")
for i, (cx, cy, w, h) in enumerate(blobs):
    x0, y0 = int(cx - w / 2), int(cy - h / 2)
    x1, y1 = int(cx + w / 2), int(cy + h / 2)
    d.rectangle([x0, y0, x1, y1], outline=(255, 0, 0), width=5)
    d.text((x0 + 8, y0 + 8), f"#{i} x={cx:.0f} y={cy:.0f} w={w} h={h}", fill=(255, 255, 0))
    print(f"  #{i} cx={cx:.1f} cy={cy:.1f} w={w} h={h}")
img.save(out)
print("saved ->", out)
