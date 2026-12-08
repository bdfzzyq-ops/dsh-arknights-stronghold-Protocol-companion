"""从历史截图中裁出界面模板，生成 assets/templates/index.json（P0-2 配套）。

没有模拟器也能跑：模板直接从 shots/*.png 裁。
每条模板会做"独特性"自检：把模板拿去整帧搜一遍，若在别处也拿到 >0.93，
说明这块画面对区分状态没帮助，会被标 ⚠ 让你换一块。

用法：
    python tools/make_templates.py            # 生成
    python tools/make_templates.py --check    # 只报告，不写文件
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.screens import ncc_map, gray  # noqa: E402

TPL_DIR = ROOT / "assets" / "templates"

# (screen, 帧, 裁剪框 x0,y0,x1,y1)
CROPS: list[tuple[str, str, tuple[int, int, int, int], str]] = [
    ("rest",  "shots/clean.png",  (820, 18, 1130, 74),   "回合·休整顶部“休息一下”胶囊"),
    ("lobby", "shots/solo3.png",  (1490, 930, 1800, 1020), "大厅右下“独立模拟”"),
    ("diff",  "shots/ind1.png",   (1435, 435, 1800, 525), "选规程右侧“规程等级1”"),
    ("prep1", "shots/ind2.png",   (1490, 930, 1800, 1020), "确认信息页“准备就绪”"),
    ("prep2", "shots/ind3.png",   (832, 40, 1135, 100),  "选策略页顶部标题"),
    ("prep3", "shots/ind5.png",   (832, 40, 1192, 100),  "自选编队页顶部标题"),
    ("dialog", "shots/esc1.png",  (555, 450, 1370, 515), "黑底确认弹窗正文"),
    ("main",  "shots/live5.png",  (1000, 190, 1660, 425), "首页右侧“终端/理智”卡片"),
    ("login", "shots/live3.png",  (809, 719, 1118, 815),  "登录页“开始唤醒”按钮"),
    ("popup", "shots/live4.png",  (865, 629, 1070, 700),  "今日配给弹窗“基础作战记录”标签"),
]


def crop(frame_path: Path, box: tuple[int, int, int, int]) -> np.ndarray:
    a = np.asarray(Image.open(frame_path).convert("RGB"))
    x0, y0, x1, y1 = box
    return a[y0:y1, x0:x1]


def uniqueness(tpl_g: np.ndarray, frame_g: np.ndarray, box) -> float:
    """整帧里除自己那块以外，第二高的 NCC。越高越不独特。"""
    m = ncc_map(frame_g, tpl_g)
    if m.size == 0:
        return 0.0
    x0, y0 = box[0], box[1]
    th, tw = tpl_g.shape
    mask = np.ones_like(m, bool)
    mask[max(0, y0 - 6):y0 + th + 6, max(0, x0 - 6):x0 + tw + 6] = False
    if not mask.any():
        return 0.0
    return float(m[mask].max())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--min-unique", type=float, default=0.93,
                    help="第二高相似度超过它就算不够独特")
    args = ap.parse_args()

    TPL_DIR.mkdir(parents=True, exist_ok=True)
    index: list[dict] = []
    bad = 0
    for screen, frame, box, desc in CROPS:
        fp = ROOT / frame
        if not fp.exists():
            print(f"✗ {screen:9s} 缺帧 {frame}")
            bad += 1
            continue
        tpl = crop(fp, box)
        frame_arr = np.asarray(Image.open(fp).convert("RGB"))
        u = uniqueness(gray(tpl), gray(frame_arr), box)
        flag = "⚠ 不够独特" if u >= args.min_unique else "✓"
        if u >= args.min_unique:
            bad += 1
        name = f"{screen}.png"
        print(f"{flag} {screen:9s} {tpl.shape[1]}x{tpl.shape[0]}  second_best={u:.3f}  {desc}")
        if not args.check:
            Image.fromarray(tpl).save(TPL_DIR / name)
            index.append({"screen": screen, "file": name, "frame": frame,
                          "box": list(box), "second_best": round(u, 3)})

    if not args.check:
        (TPL_DIR / "index.json").write_text(
            json.dumps({"templates": index}, ensure_ascii=False, indent=2),
            encoding="utf-8")
        print(f"\n写出 {len(index)} 条 → {TPL_DIR/'index.json'}")
    print(f"不独特/缺失：{bad} 条")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
