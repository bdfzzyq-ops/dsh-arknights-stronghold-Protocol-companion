"""在截图上标注候选点击点。

用法:
  python tools/ann_pts.py --src shots/full.png --out shots/ann.png --pt 1745,842,联合模拟 --pt 1488,842,个人模拟
"""
import argparse
from PIL import Image, ImageDraw, ImageFont

FONT = r"C:\Windows\Fonts\msyh.ttc"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--pt", action="append", default=[])
    ap.add_argument("--box", action="append", default=[])
    a = ap.parse_args()

    im = Image.open(a.src).convert("RGB")
    d = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype(FONT, 30)
    except OSError:
        font = ImageFont.load_default()

    for spec in a.box:
        x1, y1, x2, y2, label = spec.split(",", 4)
        x1, y1, x2, y2 = map(int, (x1, y1, x2, y2))
        d.rectangle([x1, y1, x2, y2], outline=(255, 0, 255), width=3)
        d.text((x1, max(0, y1 - 34)), label, fill=(255, 0, 255), font=font)

    for spec in a.pt:
        x, y, label = spec.split(",", 2)
        x, y = int(x), int(y)
        d.ellipse([x - 16, y - 16, x + 16, y + 16], outline=(0, 255, 0), width=4)
        d.line([x - 26, y, x + 26, y], fill=(0, 255, 0), width=2)
        d.line([x, y - 26, x, y + 26], fill=(0, 255, 0), width=2)
        tw = d.textlength(label, font=font)
        d.rectangle([x + 20, y - 44, x + 20 + tw + 8, y - 6], fill=(0, 0, 0))
        d.text((x + 24, y - 42), label, fill=(0, 255, 0), font=font)

    im.save(a.out)
    print(a.out, im.size)


if __name__ == "__main__":
    main()
