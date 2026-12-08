"""一次性诊断脚本：把地面层格心画在截图上，核对 lattice 标定与真实格子是否重合。"""
# -*- coding: utf-8 -*-
"""临时：把格心画到当前截图上，肉眼核对标定。用完可删。"""
import sys
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from core import battle

png = sys.argv[1] if len(sys.argv) > 1 else "shots/t_bench2.png"
out = sys.argv[2] if len(sys.argv) > 2 else "shots/t_grid_check.png"
im = Image.open(png).convert("RGB").copy()
dr = ImageDraw.Draw(im)
doc = battle.load_layer("ground")
n = 0
for c in doc["cells"]:
    if c.get("nature") != "ground":
        continue
    x, y = battle.cell_pt(png, "ground", c["k"], c["j"])
    dr.ellipse([x - 9, y - 9, x + 9, y + 9], outline=(255, 0, 0), width=3)
    dr.text((x + 11, y - 6), "{},{}".format(c["k"], c["j"]), fill=(255, 0, 0))
    n += 1
for k in (1, 5, 9, 10):
    x, y = battle.cell_pt(png, "high", k, 1)
    dr.rectangle([x - 28, y - 28, x + 28, y + 28], outline=(0, 255, 0), width=3)
    dr.text((x - 20, y - 50), "b{}".format(k), fill=(0, 255, 0))
im.resize((1344, 756)).save(out)
print("cells drawn:", n)
print("cell_pt(5,4)=", battle.cell_pt(png, "ground", 5, 4))
print("cell_pt(9,1)=", battle.cell_pt(png, "high", 9, 1))
print("out:", out)
