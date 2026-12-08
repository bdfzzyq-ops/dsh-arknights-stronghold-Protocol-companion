"""整备区装备识别：纯本地，不调任何 API。

做法：装备格内裁一块与模板同尺寸的块，逐模板算归一化互相关（NCC），取分最高者。
模板来自 assets/equip/<名称>.png —— 用 `python tools/equip_lib.py add <名称> <帧.png> <k>`
直接从游戏截图里裁，跟游戏同一套渲染，比网图更准。

用法：
  python tools/equip_lib.py add 源石溶剂 shots/x.png 9      # 把该格图标存成模板
  python tools/equip_lib.py scan shots/x.png                # 打印整备区五格识别结果
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
TPL = ROOT / "assets" / "equip"
TPL.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(ROOT))
from core import battle  # noqa: E402

ICON = 88          # 图标边长（识图用方形块）
SLOTS = range(5, 10)


def _crop(png, k, j=2, layer="high", size=ICON):
    im = Image.open(png).convert("RGB")
    try:                                    # 常态帧：格心 + 镜头偏移
        x, y = battle.cell_pt(png, layer, k, j)
    except Exception:                       # 弹框/非标准帧：直接用格心
        x, y = battle.cell_center(layer, k, j)
        x, y = int(x), int(y)
    half = size // 2
    return im.crop((x - half, y - half, x - half + size, y - half + size))


def _ncc(a, b):
    a = (a - a.mean()) / (a.std() + 1e-6)
    b = (b - b.mean()) / (b.std() + 1e-6)
    return float((a * b).mean())


def add(name, png, k):
    path = TPL / f"{name}.png"
    _crop(png, int(k)).save(path)
    print(f"模板已存：{path}")


def templates():
    return {p.stem: np.asarray(Image.open(p).convert("RGB"), dtype=float)
            for p in sorted(TPL.glob("*.png"))}


def scan(png, thr=0.55):
    tpls = templates()
    out = []
    for k in SLOTS:
        patch = np.asarray(_crop(png, k), dtype=float)
        if patch.std() < 8:                     # 空格子，纹理近乎均匀
            out.append((k, None, 0.0))
            continue
        best, score = None, -1.0
        for name, t in tpls.items():
            if t.shape == patch.shape:
                s = _ncc(patch, t)
                if s > score:
                    best, score = name, s
        out.append((k, best if score >= thr else None, round(score, 3)))
    return out


def harvest(png, tag=None):
    """把整备区五个格子裁出来存成待命名模板，供之后批量改名。"""
    import time as _t
    tag = tag or _t.strftime("%m%d-%H%M%S")
    saved = []
    for k in SLOTS:
        patch = _crop(png, k)
        arr = np.asarray(patch, dtype=float)
        if arr.std() < 8:                     # 空格子不存
            continue
        path = TPL / f"待命名_{tag}_k{k}.png"
        patch.save(path)
        saved.append(str(path))
    print(f"存下 {len(saved)} 张：")
    for s in saved:
        print("  " + s)
    return saved


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cmd = sys.argv[1]
    if cmd == "add":
        add(sys.argv[2], sys.argv[3], sys.argv[4])
    elif cmd == "harvest":
        harvest(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    elif cmd == "scan":
        for k, name, s in scan(sys.argv[2]):
            print(f"({k},2) {name or '空/未知'}  score={s}")


if __name__ == "__main__":
    main()
