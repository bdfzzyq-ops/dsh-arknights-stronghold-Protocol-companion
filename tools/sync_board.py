"""sync_board：扫描全场 → 拼图 → 回填台账（名字、朝向、装备、精锐）。

scan()          逐格点格心、截图、判定面板是否打开、拼 shots/sync/cells.png
sync(namemap)   在 scan 结果上补名字/精锐，写 docs/board_state.json 的 field_scan
face_dir()      脚下橙色箭头判朝向；被遮挡 → up
equip_count()   面板左下装备槽里的实心图标个数
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, r"D:\卫戍协议伴侣")
from core import battle, flows  # noqa: E402
from core.device import Device  # noqa: E402

OUT = Path(r"D:\卫戍协议伴侣\shots\sync")
STATE = Path(r"D:\卫戍协议伴侣\docs\board_state.json")
CROP = (0, 150, 700, 700)


def _sell_button(png):
    """信息面板中上方那个橙色「出售」按钮的像素数（沙地底色约 2800，真按钮 >4500）。"""
    a = np.asarray(Image.open(png).convert("RGB")).astype(int)
    r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    band = slice(330, 520), slice(900, 1400)
    rr, gg, bb = r[band], g[band], b[band]
    m = (rr > 185) & (gg > 110) & (gg < 210) & (bb < 120)
    return int(m.sum())


def has_panel(png, before_png=None):
    if _sell_button(png) < 4500:
        return False
    if before_png:
        a = np.asarray(Image.open(png).convert("L")).astype(int)
        b = np.asarray(Image.open(before_png).convert("L")).astype(int)
        w = slice(150, 560), slice(0, 700)
        if np.abs(a[w] - b[w]).mean() < 6:
            return False
    return True


def equip_of(png):
    """面板左下装备框：白框=普通装备，金框=精锐装备；无面板或无装备返回 None。"""
    if not has_panel(png):
        return None
    a = np.asarray(Image.open(png).convert("RGB")).astype(int)
    w = a[740:930, 20:210]
    r, g, b = w[:, :, 0], w[:, :, 1], w[:, :, 2]
    white = (r > 195) & (g > 195) & (b > 195)
    gold = (r > 185) & (g > 145) & (g < 215) & (b < 140)
    if int(white.sum()) > 900:
        return "white"
    if int(gold.sum()) > 900:
        return "gold"
    return None


def _largest_blob(mask):
    h, w = mask.shape
    lab = np.zeros((h, w), dtype=int)
    best, cur = [], 0
    for y in range(h):
        for x in range(w):
            if mask[y, x] and lab[y, x] == 0:
                cur += 1
                stack, pts = [(y, x)], []
                lab[y, x] = cur
                while stack:
                    cy, cx = stack.pop()
                    pts.append((cy, cx))
                    for dy in (-1, 0, 1):
                        for dx in (-1, 0, 1):
                            ny, nx = cy + dy, cx + dx
                            if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and lab[ny, nx] == 0:
                                lab[ny, nx] = cur
                                stack.append((ny, nx))
                if len(pts) > len(best):
                    best = pts
    return best


def face_dir(png, cx, cy):
    """脚下橙色箭头：单块实心且 R/G 通道 std<10.5 才认；否则 up。"""
    a = np.asarray(Image.open(png).convert("RGB")).astype(int)
    h, w = a.shape[:2]
    y0, y1 = max(0, cy - 60), min(h, cy + 140)
    x0, x1 = max(0, cx - 130), min(w, cx + 130)
    win = a[y0:y1, x0:x1]
    r, g, b = win[:, :, 0], win[:, :, 1], win[:, :, 2]
    m = (r > 205) & (g > 120) & (g < 200) & (b < 90)
    if m.sum() < 300:
        return "up"
    pts = _largest_blob(m)
    if len(pts) < 600:
        return "up"
    ys = np.array([p[0] for p in pts])
    xs = np.array([p[1] for p in pts])
    if win[ys, xs].std(axis=0)[:2].max() > 10.5:
        return "up"
    return "right" if xs.mean() > (cx - x0) else "left"


def scan():
    d = Device("127.0.0.1:16384")
    OUT.mkdir(parents=True, exist_ok=True)
    _, st = battle.settle(d)
    tiles = []
    for j in range(3, 7):
        for k in range(3, 12):
            try:
                x, y = battle.cell_center("ground", k, j)
            except Exception:
                continue
            x, y = int(x + st["dx"]), int(y + st["dy"])
            pre = str(OUT / f"_pre_{k}_{j}.png")
            shot = str(OUT / f"{k}_{j}.png")
            d.capture_png(pre)
            d.tap(x, y)                    # 用户确认：点格子中间不会被箱子挡
            time.sleep(0.95)
            d.capture_png(shot)
            if has_panel(shot, pre):
                tiles.append((k, j, x, y, shot))
            # 撤选：点顶部「休息一下」状态条。它点了不改变任何游戏内容，
            # 而点棋盘 / 商店 / 准备就绪都可能误触（误放人、误买、误开打）。
            flows.cancel_select(d, wait=0.28)
    imgs = []
    for k, j, x, y, p in tiles:
        im = Image.open(p).crop(CROP)
        canvas = Image.new("RGB", (im.width, im.height + 34), (18, 18, 18))
        canvas.paste(im, (0, 34))
        ImageDraw.Draw(canvas).text((8, 8), f"CELL {k},{j}", fill=(255, 235, 0))
        imgs.append(canvas)
    if imgs:
        w = max(i.width for i in imgs)
        sheet = Image.new("RGB", (w, sum(i.height for i in imgs)), (0, 0, 0))
        yy = 0
        for i in imgs:
            sheet.paste(i, (0, yy))
            yy += i.height
        sheet.save(str(OUT / "cells.png"))
    return tiles, str(OUT / "cells.png")


def sync(namemap=None):
    namemap = namemap or {}
    tiles, sheet = scan()
    recs = []
    for k, j, x, y, p in tiles:
        name, elite = namemap.get((k, j), (None, 0))
        eq = equip_of(p)
        recs.append({
            "cell": [k, j], "x": x, "y": y,
            "name": name, "face": face_dir(p, x, y),
            "equip1": eq,
            "equip2": None,
            "elite": elite,
        })
    st = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    st["field_scan"] = recs
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    return recs, sheet


if __name__ == "__main__":
    recs, sheet = sync({})
    print(json.dumps([(r["cell"], r["face"]) for r in recs], ensure_ascii=False))
    print("sheet:", sheet)
