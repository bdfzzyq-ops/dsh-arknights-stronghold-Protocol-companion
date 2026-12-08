"""临时探针：扫顶部与右下角，定位「回合 / 资金 / 等级」的实际坐标。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core import vision

png = sys.argv[1] if len(sys.argv) > 1 else "shots/s44.png"
img = vision._load(png)
print("shape", img.shape)

for name, box in (
    ("top", (360, 0, 1300, 120)),
    ("right_top", (1500, 90, 1920, 200)),
    ("br_money", (1600, 640, 1920, 800)),
    ("br_level", (1600, 820, 1920, 1000)),
    ("bottom_cards", (600, 700, 1700, 1080)),
):
    rows = vision.ocr_region(img, box, scale=2.0)
    txt = [(r["text"], round(r["conf"], 2), r["x"], r["y"]) for r in rows]
    print(f"\n[{name}] {box} -> {len(txt)}")
    for t in txt[:14]:
        print("   ", t)
