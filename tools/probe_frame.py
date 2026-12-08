"""在一张战斗帧上画出地面层/高台层格心，用来核对格网标定是否还成立。

用法:
  python tools/probe_frame.py --src shots/tut_frame.png --out shots/overlay.png [--layer ground|high|both]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw, ImageFont
import numpy as np

from core import battle as B

FONT = r"C:\Windows\Fonts\msyh.ttc"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--layer", default="both")
    ap.add_argument("--no-label", action="store_true")
    a = ap.parse_args()

    st = B.check_scale(a.src)
    print("check_scale:", st)
    print("gate_cell:", B.gate_cell(B.load(a.src)))
    print("gate_area:", B.gate_area(B.load(a.src)))

    img = Image.open(a.src).convert("RGB")
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(FONT, 22)
    except OSError:
        font = ImageFont.load_default()

    for layer, color in (("ground", (0, 255, 0)), ("high", (255, 0, 255))):
        if a.layer not in ("both", layer):
            continue
        doc = B.load_layer(layer)
        for c in doc["cells"]:
            try:
                x, y = B.cell_pt(a.src, layer, c["k"], c["j"])
            except Exception as exc:  # noqa: BLE001
                print("skip", layer, c["k"], c["j"], exc)
                continue
            d.ellipse([x - 6, y - 6, x + 6, y + 6], outline=color, width=2)
            if not a.no_label:
                d.text((x + 7, y - 11), f"{c['k']},{c['j']}", fill=color, font=font)
    img.save(a.out)
    print("saved", a.out)


if __name__ == "__main__":
    main()
