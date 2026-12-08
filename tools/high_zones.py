"""按用户口述的层目录给高台层格子打性质并渲染。

    python tools/high_zones.py --cells docs/maps/M_sand01_dev/high_j1to7.json \
        --out docs/maps/M_sand01_dev/high_cells.json --png shots/high_zones.png
"""
import argparse
import json

from PIL import Image, ImageDraw

FILL = {
    "bench_unit": (255, 225, 80, 95),
    "bench_equip": (200, 125, 255, 95),
    "obstacle": (255, 150, 60, 95),
    "gate_red": (255, 90, 90, 110),
    "gate_blue": (60, 220, 255, 110),
    "ground": (90, 220, 150, 60),
    "unknown": (210, 210, 220, 30),
}
EDGE = {
    "bench_unit": (255, 235, 120, 255),
    "bench_equip": (215, 150, 255, 255),
    "obstacle": (255, 175, 90, 255),
}

# 用户 m01592 口述
BENCH_UNIT = [(k, 1) for k in range(1, 11)]          # 1,1 ~ 10,1
BENCH_EQUIP = [(k, 2) for k in range(5, 10)]          # 5,2 ~ 9,2
OBSTACLE = (
    [(k, 2) for k in range(1, 5)]                     # 1,2 ~ 4,2
    + [(10, 2), (11, 2)]
    + [(k, j) for j in range(4, 7) for k in (2, 3)]   # 2,4 ~ 3,6
    + [(6, 7), (7, 7)]
    + [(k, 3) for k in range(6, 9)]                   # 6,3 ~ 8,3
    + [(11, 4), (11, 5)]
)


def nature_of(k, j):
    if (k, j) in BENCH_UNIT:
        return "bench_unit"
    if (k, j) in BENCH_EQUIP:
        return "bench_equip"
    if (k, j) in OBSTACLE:
        return "obstacle"
    return "unknown"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cells", default="docs/maps/M_sand01_dev/high_j1to7.json")
    ap.add_argument("--out", default="docs/maps/M_sand01_dev/high_cells.json")
    ap.add_argument("--png", default="shots/high_zones.png")
    ap.add_argument("--src", default="")
    args = ap.parse_args()

    doc = json.load(open(args.cells, encoding="utf-8"))
    src = args.src or doc.get("source_image") or "shots/cl1.png"
    cells = []
    tally = {}
    for c in doc["cells"]:
        nat = nature_of(c["k"], c["j"])
        cells.append({"k": c["k"], "j": c["j"], "nature": nat,
                      "quad": c["quad"],
                      "center": [round(sum(p[0] for p in c["quad"]) / 4, 1),
                                 round(sum(p[1] for p in c["quad"]) / 4, 1)]})
        tally[nat] = tally.get(nat, 0) + 1
    doc["cells"] = cells
    doc["layer"] = "high"
    doc["map_id"] = "M_sand01@1K-high"
    json.dump(doc, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{len(cells)} cells -> {args.out}  {tally}")

    im = Image.open(src).convert("RGB")
    dr = ImageDraw.Draw(im, "RGBA")
    for c in cells:
        pts = [tuple(p) for p in c["quad"]]
        dr.polygon(pts, fill=FILL[c["nature"]],
                   outline=EDGE.get(c["nature"], (200, 200, 210, 200)))
        cx, cy = c["center"]
        if c["nature"] != "unknown":
            dr.text((cx - 12, cy - 5), f"{c['k']},{c['j']}", fill=(20, 20, 20))
    im.save(args.png)
    print("png ->", args.png)


if __name__ == "__main__":
    main()
