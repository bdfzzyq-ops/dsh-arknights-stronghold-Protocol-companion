"""左下角原点直角坐标系底图生成器（x、y 同刻度，原点在左下角 (0,0)）。

坐标约定：原点 = 画面左下角，x 向右、y 向上，单位像素（1920x1080）。
x 与 y 刻度完全一致：都按 0,10,20,... 从原点起算。

用法：
  python tools/grid_axes.py                                   # 全画面，细格 10px
  python tools/grid_axes.py --box 0,60,960,860 --zoom 2       # 左半 2 倍
  python tools/grid_axes.py --step 5 --alpha 70               # 更细
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W_FULL, H_FULL = 1920, 1080


def font(sz: int):
    for n in ("msyh.ttc", "simhei.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(n, sz)
        except OSError:
            continue
    return ImageFont.load_default()


def render(src, out, box=None, step=10, mid=50, major=100, zoom=1.0, alpha=95, label=True):
    base = Image.open(src).convert("RGB")
    if box:
        base = base.crop(tuple(box))
    if zoom != 1.0:
        base = base.resize((int(base.size[0] * zoom), int(base.size[1] * zoom)), Image.LANCZOS)
    W, H = base.size
    over = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    x0, y0, x1, y1 = box if box else (0, 0, W_FULL, H_FULL)

    def px_of(X):
        return (X - x0) * zoom

    def py_of(Y):
        return (Y - y0) * zoom          # Y 是设备系（自上而下）

    # 竖线：x 直接是 bl 坐标
    for X in range(x0 - x0 % step, x1 + 1, step):
        px = px_of(X)
        if not (0 <= px < W):
            continue
        if X % major == 0:
            d.line([(px, 0), (px, H)], fill=(255, 70, 70, 205), width=1)
        elif X % mid == 0:
            d.line([(px, 0), (px, H)], fill=(90, 200, 255, 150), width=1)
        else:
            d.line([(px, 0), (px, H)], fill=(70, 170, 255, alpha), width=1)

    # 横线：按 bl 的 y 起算，保证 y 刻度也是 0,50,100...
    my_lo, my_hi = H_FULL - y1, H_FULL - y0
    for my in range(my_lo - my_lo % step, my_hi + 1, step):
        Y = H_FULL - my
        if Y >= H_FULL:
            Y = H_FULL - 1               # y=0 就是画面最下一行
        py = py_of(Y)
        if not (0 <= py < H):
            continue
        if my % major == 0:
            d.line([(0, py), (W, py)], fill=(255, 70, 70, 205), width=1)
        elif my % mid == 0:
            d.line([(0, py), (W, py)], fill=(90, 200, 255, 150), width=1)
        else:
            d.line([(0, py), (W, py)], fill=(70, 170, 255, alpha), width=1)

    img = Image.alpha_composite(base.convert("RGBA"), over)
    d2 = ImageDraw.Draw(img)
    f = font(max(14, int(15 * min(zoom, 1.6))))
    if label:
        for X in range(x0 - x0 % mid, x1 + 1, mid):
            px = px_of(X)
            if 0 <= px < W - 30:
                d2.text((px + 1, 2), str(X), font=f, fill=(255, 255, 0), stroke_width=2, stroke_fill=(0, 0, 0))
                d2.text((px + 1, H - f.size - 3), str(X), font=f, fill=(255, 255, 0), stroke_width=2, stroke_fill=(0, 0, 0))
        for my in range(my_lo - my_lo % mid, my_hi + 1, mid):
            Y = H_FULL - my
            if Y >= H_FULL:
                Y = H_FULL - 1
            py = py_of(Y)
            if 0 <= py < H - 14:
                d2.text((2, py + 1), str(my), font=f, fill=(255, 255, 0), stroke_width=2, stroke_fill=(0, 0, 0))
                d2.text((W - 42, py + 1), str(my), font=f, fill=(255, 255, 0), stroke_width=2, stroke_fill=(0, 0, 0))
        # 原点标注
        ox, oy = px_of(0), py_of(H_FULL - 1)
        if -20 <= ox < W and -20 <= oy < H:
            d2.text((max(2, ox + 4), min(H - 22, oy - 18)), "0,0", font=font(int(18 * min(zoom, 1.6))),
                    fill=(0, 255, 0), stroke_width=2, stroke_fill=(0, 0, 0))
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out)
    print(out, img.size)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="shots/desel.png")
    ap.add_argument("--out", default="shots/grid10.png")
    ap.add_argument("--box", default=None, help="x0,y0,x1,y1 裁切（设备像素，y 自上而下）")
    ap.add_argument("--step", type=int, default=10)
    ap.add_argument("--mid", type=int, default=50)
    ap.add_argument("--major", type=int, default=100)
    ap.add_argument("--zoom", type=float, default=1.0)
    ap.add_argument("--alpha", type=int, default=95)
    ap.add_argument("--no-label", action="store_true")
    a = ap.parse_args(argv)
    box = tuple(int(v) for v in a.box.split(",")) if a.box else None
    render(a.src, a.out, box=box, step=a.step, mid=a.mid, major=a.major,
           zoom=a.zoom, alpha=a.alpha, label=not a.no_label)


if __name__ == "__main__":
    main(sys.argv[1:])
