"""把人工报点文本转成 cells.json。

points.txt 每行一格，空格分隔：
    k,j  x1,y1  x2,y2  x3,y3  x4,y4  [性质]
* 四点顺序随便写，脚本会按 上/右/下/左 自动排。
* 性质可省：ground 地面 / high 高台 / obstacle 障碍 / gate_blue 蓝门 / gate_red 红门 / forbid 禁
* 只报中心也行：k,j  cx,cy            → 记为 center_only，不画格子
* # 开头为注释。

用法：
    python tools/points_to_cells.py docs/maps/M_sand01_dev/points.txt \
        --src shots/desel.png --out docs/maps/M_sand01_dev/cells.json
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

VALID = {"ground", "high", "obstacle", "gate_blue", "gate_red", "forbid"}


def parse(path: Path, origin: str = "bl", height: int = 1080):
    """origin=bl：报点按「左下角原点、y 向上」的数学系；写进 cells.json 时翻成设备系。"""
    cells = []
    for ln, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.split("#")[0].strip()
        if not line:
            continue
        toks = re.split(r"\s+", line)
        k, j = [int(v) for v in toks[0].split(",")]
        pts, nature = [], None
        for t in toks[1:]:
            if t.lower() in VALID or t in ("地面", "高台", "障碍", "蓝门", "红门", "禁"):
                nature = {"地面": "ground", "高台": "high", "障碍": "obstacle",
                          "蓝门": "gate_blue", "红门": "gate_red", "禁": "forbid"}.get(t, t.lower())
                continue
            x, y = [float(v) for v in t.split(",")]
            pts.append([x, y])
        if len(pts) not in (1, 4):
            raise SystemExit(f"{path}:{ln} 点数={len(pts)}，要 4 个顶点或 1 个中心")
        if origin == "bl":
            pts = [[x, height - y] for x, y in pts]
        cells.append({"k": k, "j": j, "nature": nature or "forbid",
                      "quad": pts if len(pts) == 4 else [],
                      "center_only": pts[0] if len(pts) == 1 else None})
    return cells


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("txt")
    ap.add_argument("--src", default="shots/desel.png")
    ap.add_argument("--map-id", default="M_sand01")
    ap.add_argument("--out", default="docs/maps/M_sand01_dev/cells.json")
    ap.add_argument("--origin", choices=("bl", "tl"), default="bl",
                    help="bl=左下角原点、y 向上（默认，配合 shots/axes_bl.png）；tl=截图原始像素")
    a = ap.parse_args()
    cells = parse(Path(a.txt), origin=a.origin)
    ks = [c["k"] for c in cells]
    js = [c["j"] for c in cells]
    data = {"map_id": a.map_id, "source_image": a.src, "source_size": [1920, 1080],
            "k_range": [min(ks), max(ks)], "j_range": [min(js), max(js)], "cells": cells}
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    q = sum(1 for c in cells if len(c["quad"]) == 4)
    print(f"{out}  cells={len(cells)}  四点格={q}  中心格={len(cells) - q}")


if __name__ == "__main__":
    main()
