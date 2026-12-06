"""认一遍主界面的所有按键：裁模板 + 校验 + 写 calib + 出标注图。

用的时候只改 ELEMENTS。坐标给的是 1920x1080 原图里的中心点，(w,h) 是裁多大一块。
跑完会：
  1. 把每个按键裁成 assets/templates/ui/<名字>.png
  2. 用模板匹配自己校验一遍（分数应该 >= 0.9，低了说明框歪了）
  3. 写 core/calib.json 的 screens.main.<名字> = "x,y"
  4. 存一张带编号的标注图 shots/ui-labeled.png，编号和名字的对照打印出来

用法：
  python tools/name_ui.py --image shots/ui-main.png
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from core import vision  # noqa: E402

# 名字, 中心 x, 中心 y, 宽, 高（全部是 1920x1080 原图坐标）
ELEMENTS = [
    ('settings', 57, 42, 50, 50),
    ('notice', 150, 45, 46, 46),
    ('mail', 240, 45, 50, 46),
    ('daily', 382, 45, 50, 50),
    ('activity', 465, 45, 46, 46),
    ('newbie_guide', 600, 42, 300, 50),
    ('sanity_plus', 1103, 268, 56, 56),
    ('sanity_card', 1180, 280, 200, 200),
    ('terminal', 1450, 280, 210, 220),
    ('event_banner', 1750, 280, 240, 220),
    ('squad', 1201, 531, 300, 160),
    ('operators', 1597, 531, 380, 190),
    ('shop_center', 1255, 710, 200, 110),
    ('recruit_tab', 1400, 660, 140, 60),
    ('recruit_public', 1445, 725, 180, 70),
    ('headhunt', 1705, 725, 190, 70),
    ('mission', 1210, 907, 280, 180),
    ('base', 1546, 940, 320, 200),
    ('depot', 1750, 900, 160, 150),
    ('avatar', 200, 428, 120, 120),
    ('view_profile', 378, 562, 56, 56),
    ('change_char', 465, 562, 56, 56),
    ('news', 160, 888, 200, 110),
    ('newbie_pack', 180, 975, 280, 80),
    ('friends', 480, 830, 200, 80),
    ('archive', 480, 905, 190, 80),
]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", default="shots/ui-main.png")
    ap.add_argument("--min-score", type=float, default=0.9)
    args = ap.parse_args(argv)

    img_path = ROOT / args.image
    rgb = vision.load_rgb(img_path)
    h_img, w_img = rgb.shape[:2]

    calib_path = ROOT / "core" / "calib.json"
    calib = json.loads(calib_path.read_text(encoding="utf-8"))
    screens = calib.setdefault("screens", {})
    main_map = screens.setdefault("main", {})

    hits = []
    rows = []
    for i, (name, cx, cy, w, h) in enumerate(ELEMENTS, start=1):
        x = max(0, min(w_img - w, cx - w // 2))
        y = max(0, min(h_img - h, cy - h // 2))
        patch = rgb[y : y + h, x : x + w]
        dest = ROOT / "assets" / "templates" / "ui" / f"{name}.png"
        dest.parent.mkdir(parents=True, exist_ok=True)
        vision.save_rgb(patch, dest)

        res = vision.find_one(rgb, patch, threshold=args.min_score)
        score = res["score"] if res else 0.0
        main_map[name] = [cx, cy]
        hits.append({"x": x, "y": y, "w": w, "h": h, "score": score})
        rows.append((i, name, cx, cy, score))

    calib_path.write_text(json.dumps(calib, ensure_ascii=False, indent=2), encoding="utf-8")

    # 标注图
    canvas = Image.fromarray(rgb.copy())
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 30)
    except Exception:
        font = ImageFont.load_default()
    for i, name, cx, cy, score in rows:
        draw.rectangle([cx - 18, cy - 18, cx + 18, cy + 18], outline=(255, 60, 60), width=3)
        label = f"{i}"
        draw.text((cx + 22, cy - 16), label, fill=(255, 255, 0), font=font)
    out = ROOT / "shots" / "ui-labeled.png"
    canvas.save(out)

    print(f"{'#':>3}  {'name':<16} {'x':>5} {'y':>5}  score")
    bad = []
    for i, name, cx, cy, score in rows:
        flag = "" if score >= args.min_score else "  <-- 框歪了"
        if score < args.min_score:
            bad.append(name)
        print(f"{i:>3}  {name:<16} {cx:>5} {cy:>5}  {score:.3f}{flag}")
    print(f"\n标注图: {out}")
    print(f"calib 写入: screens.main.*（{len(rows)} 项）")
    if bad:
        print("需要重测: " + ", ".join(bad))


if __name__ == "__main__":
    main()
