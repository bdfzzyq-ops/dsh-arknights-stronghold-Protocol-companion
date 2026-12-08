"""裁一块画面放大，并在四边标出真实坐标刻度，方便报点。"""
import argparse

from PIL import Image, ImageDraw, ImageFont


def _font(size):
    for name in ("msyh.ttc", "simhei.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--box", required=True, help="x0,y0,x1,y1")
    ap.add_argument("--zoom", type=float, default=2.0)
    ap.add_argument("--step", type=int, default=50)
    a = ap.parse_args(argv)

    x0, y0, x1, y1 = (int(v) for v in a.box.split(","))
    im = Image.open(a.src).convert("RGB").crop((x0, y0, x1, y1))
    w, h = int(im.width * a.zoom), int(im.height * a.zoom)
    im = im.resize((w, h), Image.LANCZOS)

    pad = 46
    out = Image.new("RGB", (w + 2 * pad, h + 2 * pad), (10, 12, 16))
    out.paste(im, (pad, pad))
    d = ImageDraw.Draw(out)
    f = _font(20)

    for x in range(x0 - x0 % a.step + a.step, x1, a.step):
        px = pad + int((x - x0) * a.zoom)
        d.line([(px, pad), (px, pad + h)], fill=(255, 70, 70), width=1)
        d.text((px + 2, pad - 24), str(x), font=f, fill=(255, 200, 90))
        d.text((px + 2, pad + h + 2), str(x), font=f, fill=(255, 200, 90))

    for y in range(y0 - y0 % a.step + a.step, y1, a.step):
        py = pad + int((y - y0) * a.zoom)
        d.line([(pad, py), (pad + w, py)], fill=(70, 110, 255), width=1)
        d.text((2, py - 10), str(y), font=f, fill=(150, 210, 255))
        d.text((pad + w + 4, py - 10), str(y), font=f, fill=(150, 210, 255))

    out.save(a.out)
    print(f"{a.out} box=({x0},{y0},{x1},{y1}) zoom={a.zoom} step={a.step}")


if __name__ == "__main__":
    main()
