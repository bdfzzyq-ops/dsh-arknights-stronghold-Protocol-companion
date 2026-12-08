"""高台层实测锚点 -> 拟合 -> 生成 j=1..6 整层。"""
import json
import sys

sys.path.insert(0, "tools")
from lattice_h import cell_quad, fit  # noqa: E402
from map_draw_v2 import quad_center  # noqa: E402

J1 = "docs/maps/M_sand01_dev/high_j1.json"
OUT = "docs/maps/M_sand01_dev/high_j1to7.json"

# (k, j) -> 四角，顺序 左下、右下、左上、右上（设备坐标，y 向下）
ANCHORS = {
    (1, 2): [[161, 840], [305, 840], [197, 710], [335, 710]],
    (5, 2): [[743, 840], [888, 840], [752, 710], [890, 710]],
    (10, 2): [[1467, 840], [1607, 840], [1442, 710], [1585, 710]],
    (2, 6): [[413, 369], [535, 369], [435, 278], [552, 278]],
    # (11,5)：左下 1530,607 右下 1656,607 左上 1507,710 右上 1628,710
    (11, 5): [[1530, 473], [1656, 473], [1507, 370], [1628, 370]],
    # (6,7)：y上 890 y下 803，左上 904 左下 902 右上 1015 右下 1017
    (6, 7): [[902, 277], [1017, 277], [904, 190], [1015, 190]],
}

known = json.load(open(J1, encoding="utf-8"))["cells"]
for (k, j), quad in ANCHORS.items():
    known.append({"k": k, "j": j, "quad": quad})

h, mean, mx, n = fit(known)
print(f"fit n={n} mean={mean:.2f}px max={mx:.2f}px")

rows = {}
for j in range(1, 8):
    cells = []
    for k in range(1, 13):
        quad = cell_quad(h, k, j)
        cx, cy = quad_center(quad)
        cells.append({
            "k": k, "j": j, "nature": "forbid" if k == 12 else "unknown", "quad": quad,
            "center": [round(cx, 1), round(cy, 1)],
            "w": round(quad[1][0] - quad[0][0], 1),
            "h": round(quad[0][1] - quad[2][1], 1),
        })
    rows[j] = cells

# 实测格直接覆盖回生成结果
for c in known:
    j = c["j"]
    if j not in rows:
        continue
    cx, cy = quad_center(c["quad"])
    item = {
        "k": c["k"], "j": j, "nature": "unknown", "quad": c["quad"],
        "center": [round(cx, 1), round(cy, 1)],
        "w": round(c["quad"][1][0] - c["quad"][0][0], 1),
        "h": round(c["quad"][0][1] - c["quad"][2][1], 1),
    }
    for i, cell in enumerate(rows[j]):
        if cell["k"] == c["k"]:
            rows[j][i] = item
            break

for j in sorted(rows):
    c0 = rows[j][0]
    print(f"j={j}: bl y=[{1080 - c0['quad'][0][1]:.0f},{1080 - c0['quad'][2][1]:.0f}] "
          f"h={c0['h']:.0f} w={c0['w']:.0f}~{rows[j][-1]['w']:.0f}")

allcells = [c for j in sorted(rows) for c in rows[j]]
data = {
    "map_id": "M_sand01@1K-high-j1to7",
    "source_image": "shots/grid10_clean.png",
    "source_size": [1920, 1080],
    "layer": "high",
    "homography": h.tolist(),
    "fit": {"mean": mean, "max": mx, "n": n},
    "anchors": [[k, j] for (k, j) in ANCHORS],
    "cells": allcells,
}
json.dump(data, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"cells={len(allcells)} -> {OUT}")

