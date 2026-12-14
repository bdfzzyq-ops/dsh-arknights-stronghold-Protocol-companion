"""棋盘上的"以格子中心为准"原语。

设计要点（踩坑记）
------------------
* 画面只有两种比例尺：**商店打开**和**商店关闭**。拿起干员不算缩放——拿起时游戏会自动收起商店，
  看起来像放大。所以动干员/装备前一律 `ensure_shop_closed`，落点只在收起态有效。
* 坐标以**格子中心**为准：格心由格网参数（docs/maps/*/lattice.json）算出，
  即 `origin + (k+0.5)*u + (j+0.5)*v`，k 向右、j 向上，origin 用左下角原点。
* 只依赖 numpy + Pillow，不引入 scipy。

坐标系约定：所有入参/出参都是设备坐标系（1920x1080 逻辑像素）。
"""

from __future__ import annotations

import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

# ---------------------------------------------------------------- 图像工具


def snap(dev, path: str | Path = "shots/_battle.png") -> np.ndarray:
    """截一张存盘并返回 RGB 数组（存盘便于事后复盘）。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    dev.capture_png(path)
    return np.asarray(Image.open(path).convert("RGB")).astype(np.int16)


def load(path: str | Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGB")).astype(np.int16)


def _centroid(mask: np.ndarray, box=None, min_px: int = 60):
    if box:
        x0, y0, x1, y1 = box
        m = np.zeros_like(mask)
        m[y0:y1, x0:x1] = mask[y0:y1, x0:x1]
        mask = m
    ys, xs = np.nonzero(mask)
    if len(xs) < min_px:
        return None
    return float(xs.mean()), float(ys.mean())


def _densest(mask: np.ndarray, win=(96, 56)) -> tuple[float, float] | None:
    """把 mask 按 win 窗口做盒式求和，返回最密窗口的中心（不依赖 scipy）。"""
    w, h = win
    m = mask.astype(np.float32)
    c = np.cumsum(np.cumsum(m, axis=0), axis=1)
    c = np.pad(c, ((1, 0), (1, 0)))
    s = c[h:, w:] - c[:-h, w:] - c[h:, :-w] + c[:-h, :-w]
    iy, ix = np.unravel_index(np.argmax(s), s.shape)
    if s[iy, ix] < 200:
        return None
    return float(ix + w / 2), float(iy + h / 2)


# ---------------------------------------------------------------- 检测器


def bench_sprite(img: np.ndarray, band=(880, 1500, 560, 820)):
    """整备区（下方木台）里最明显的深色精灵质心。"""
    r, g, b = img[:, :, 0], img[:, :, 1], img[:, :, 2]
    dark = (r + g + b) < 300
    return _centroid(dark, box=band, min_px=150)


def hover_cell(img: np.ndarray, near: tuple[int, int] | None = None, pad: int = 170):
    """悬停态下"被拖着的那个干员"≈ 它所在格的中心（棋盘内最明显的一坨深色精灵）。

    比"找亮绿环"稳：绿幕在放大画面里会连成一大片，取不到环心。
    """
    if near is None:
        return _largest_dark(img, band=(420, 1720, 180, 780))
    return unit_cell(img, near, pad=pad)


def _largest_dark(img: np.ndarray, band=(420, 1720, 180, 780)):
    """棋盘区域内像素最多的一坨深色（= 最大的干员精灵）。"""
    r, g, b = img[:, :, 0], img[:, :, 1], img[:, :, 2]
    dark = (r + g + b) < 300
    x0, y0, x1, y1 = band
    m = np.zeros_like(dark)
    m[y0:y1, x0:x1] = dark[y0:y1, x0:x1]
    return _densest(m, win=(120, 90))


def unit_cell(img: np.ndarray, near: tuple[int, int], pad: int = 130):
    """已上场干员所在的格子：取 near 附近最明显的深色精灵质心。"""
    x, y = near
    box = (max(0, x - pad), max(0, y - pad * 2 // 3), x + pad, y + pad * 2 // 3)
    r, g, b = img[:, :, 0], img[:, :, 1], img[:, :, 2]
    dark = (r + g + b) < 300
    return _centroid(dark, box=box, min_px=150)


def gate_cell(img: np.ndarray, band=(380, 300, 1200, 690)):
    """蓝门（部署点）中心：青色菱形。判断「现在是不是标定时的尺度」用的天然地标。

    只在棋盘区域内找，避免被右侧 UI 的青色按钮污染。
    """
    r, g, b = img[:, :, 0], img[:, :, 1], img[:, :, 2]
    m = (b > 200) & (b - r > 90) & (g > 170)
    x0, y0, x1, y1 = band
    mm = np.zeros_like(m)
    mm[y0:y1, x0:x1] = m[y0:y1, x0:x1]
    return _centroid(mm, min_px=250)


def gate_area(img: np.ndarray, band=(380, 300, 1200, 690)):
    """蓝门青色像素数。商店展开=放大，面积会明显变大（实测 1.66 倍，线性约 1.29 倍）。"""
    r, g, b = img[:, :, 0], img[:, :, 1], img[:, :, 2]
    m = (b > 200) & (b - r > 90) & (g > 170)
    x0, y0, x1, y1 = band
    return int(m[y0:y1, x0:x1].sum())


# ---------------------------------------------------------------- 落子


@dataclass
class PlaceResult:
    ok: bool
    hover: tuple[float, float] | None
    target: tuple[float, float] | None
    frames: list[Path]
    note: str = ""


def place_two_phase(
    dev,
    src_xy: tuple[int, int],
    target_xy: tuple[int, int],
    facing: tuple[int, int] = (1, 0),
    facing_px: int = 150,
    park_xy: tuple[int, int] | None = None,
    shot_dir: str | Path = "shots/place",
    settle: float = 0.9,
    verbose: bool = True,
) -> PlaceResult:
    """两段式落子：整备区精灵 → 悬停(停车场) → 目标格中心（同时定朝向）。

    * `target_xy`：目标格中心（**变焦前**画面的坐标）。替换时传被替换干员的精灵质心。
    * `park_xy`：第一段的落脚点，默认在目标左侧约一格；只要它在目标附近、
      且与目标拉开 ≥150px，第二段就能把两者区分开。
    """
    shot_dir = Path(shot_dir)
    shot_dir.mkdir(parents=True, exist_ok=True)
    frames: list[Path] = []
    park = park_xy or (target_xy[0] - 175, target_xy[1])

    def log(msg: str) -> None:
        if verbose:
            print(msg)

    # ---- 第一段：拖起来（落点故意偏一格，进入稳定悬停态）
    dev.drag_dd(int(src_xy[0]), int(src_xy[1]), int(park[0]), int(park[1]), ms=1300)
    time.sleep(settle)
    f1 = shot_dir / "1_hover.png"
    img1 = snap(dev, f1)
    frames.append(f1)

    dragged = unit_cell(img1, park, pad=110)
    existing = unit_cell(img1, target_xy, pad=110)
    log(f"[两段式] 悬停格={dragged} 目标格={existing}")
    if dragged is None:
        return PlaceResult(False, None, existing, frames, "no-hover")

    # ---- 第二段：在放大画面里，把悬停的干员拖到目标格
    if existing is not None and (abs(existing[0] - dragged[0]) > 40 or abs(existing[1] - dragged[1]) > 40):
        dev.drag_dd(int(dragged[0]), int(dragged[1]), int(existing[0]), int(existing[1]), ms=700)
        time.sleep(0.45)
        dropped = existing
    else:
        dropped = dragged  # 目标格没人（纯摆放），第一段已经把它放到位了

    # ---- 朝向：从落点朝目标方向轻推
    dx, dy = facing
    dev.drag_dd(int(dropped[0]), int(dropped[1]), int(dropped[0] + dx * facing_px),
                int(dropped[1] + dy * facing_px), ms=600)
    time.sleep(settle)

    f2 = shot_dir / "2_done.png"
    snap(dev, f2)
    frames.append(f2)
    return PlaceResult(True, dragged, dropped, frames, "dropped")


def replace_with(dev, src_xy, occupied_xy, **kw) -> PlaceResult:
    """替换：把整备区干员拖到"已被占用"的格子上（target 用那个干员的精灵质心）。"""
    return place_two_phase(dev, src_xy, occupied_xy, **kw)


# ---------------------------------------------------------------- 变焦标定


def estimate_scale(before: np.ndarray, after: np.ndarray, center=None):
    """用蓝门地标估变焦倍率（假设以画面中心为缩放锚点）。"""
    h, w = before.shape[:2]
    cx, cy = center or (w / 2, h / 2)
    g1, g2 = gate_cell(before), gate_cell(after)
    if not (g1 and g2):
        return None
    d1 = ((g1[0] - cx) ** 2 + (g1[1] - cy) ** 2) ** 0.5
    d2 = ((g2[0] - cx) ** 2 + (g2[1] - cy) ** 2) ** 0.5
    if d1 < 1:
        return None
    return d2 / d1, g1, g2


def _main(argv: list[str]) -> int:
    """离线自检 / 变焦标定。

      python core/battle.py selftest shots/rp1.png      # 检悬停格
      python core/battle.py gate shots/clean.png        # 检蓝门
      python core/battle.py zoom 前.png 后.png           # 估变焦倍率
    """
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "selftest" and len(argv) > 1:
        img = load(argv[1])
        print("bench_sprite:", bench_sprite(img))
        print("hover_cell  :", hover_cell(img))
        print("gate_cell   :", gate_cell(img))
        return 0
    if cmd == "gate" and len(argv) > 1:
        print("gate:", gate_cell(load(argv[1])))
        return 0
    if cmd == "zoom" and len(argv) > 2:
        r = estimate_scale(load(argv[1]), load(argv[2]))
        print("scale, gate_before, gate_after =", r)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))


def grab_active(dev, shot: str = "shots/_grab.png"):
    """屏幕上是否还粘着「拖拽中的牌」——判据是左上那块红色「点击取消」。

    拖到不可放的格子上时游戏不会自动松手：牌一直跟着指针，画面上留着白菱形
    选择框、绿格高亮和右下「拖拽至此售出」。不清掉它，后面每一次点击都会被
    当成「正在放牌」，验收会连锁失败（实测 equip 第 3 次之后 sell 全挂）。
    """
    import numpy as _np
    from PIL import Image
    from core import grid as _grid
    dev.capture_png(shot)
    a = _np.asarray(Image.open(shot).convert("RGB")).astype(_np.int16)
    try:
        cx, cy = _grid.resolve_xy(_grid.load(), "screens.hf.grab_cancel")
    except Exception:
        cx, cy = 758, 158
    sub = a[max(0, int(cy) - 45):int(cy) + 45, max(0, int(cx) - 80):int(cx) + 80]
    if sub.size == 0:
        return False
    r, g, b = sub[:, :, 0], sub[:, :, 1], sub[:, :, 2]
    return int(((r > 170) & (g < 80) & (b < 80)).sum()) > 1500


def clear_grab(dev, shot: str = "shots/_grab.png"):
    """粘着牌就点「点击取消」清掉，返回是否动过手。"""
    import time
    if not grab_active(dev, shot=shot):
        return False
    from core import grid as _grid
    x, y = _grid.resolve_xy(_grid.load(), "screens.hf.grab_cancel")
    dev.tap(int(x), int(y))
    time.sleep(0.9)
    return True


def _shop_toggle_pt():
    """商店开合按钮的点击位：优先 calib 的 screens.hf.shop_toggle。

    screens.SHOP_BTN=(1877,1012) 是模板窗口中心，压在右下那个机器人头像上，
    拿它去点开合按钮根本点不动——实测收起失败，sell 直接抛「商店未能收起」。
    calib 里的 (1700,945) 落在「≪展开 / ≫收起」那行文字上，是真能点的。
    """
    try:
        from core import grid
        return tuple(int(v) for v in
                     grid.resolve_xy(grid.load(), "screens.hf.shop_toggle"))
    except Exception:
        from core.screens import SHOP_BTN
        return SHOP_BTN


def ensure_shop_closed(dev, tries: int = 3):
    """把商店条收起（幂等）。返回 'closed' / 'open' / None（拿不准）。

    为什么必须先收起：拿起干员/装备时游戏会自动收起商店，版面随之重排；
    若按展开态坐标落子就会放歪。所以任何拖拽前先手动收起，坐标才稳定。
    """
    import numpy as np
    from PIL import Image
    from core.screens import shop_state
    btn = _shop_toggle_pt()
    for i in range(tries):
        dev.capture_png("shots/_shop.png")
        st = shop_state(np.asarray(Image.open("shots/_shop.png").convert("RGB")))
        if st == "closed":
            return "closed"
        if st is None and i > 0:      # 点过一次还拿不准，就别再瞎点了
            return None
        dev.tap(*btn)
        import time as _t
        _t.sleep(1.3)
    dev.capture_png("shots/_shop.png")
    st = shop_state(np.asarray(Image.open("shots/_shop.png").convert("RGB")))
    return st


def require_shop_closed(dev, tries: int = 4):
    """拖整备区干员/装备前的铁律：商店必须收起。

    2026-12-08 复核（AC-SP-1 规程1，回合1 休整期）：
    - 收起态（右下只剩「≪展开」）：整备区完整可见，bench_slots 格心 y=910 正好
      套住干员脚底，bench_unit_at 逐格判定 k9/k10 命中、k1..k8 全空；
      手工 drag_dd(1401,880 → 835,553) 一次落子成功（剩余可放置 8→7）。
    - 展开态：整备区被四张卡牌盖住，bench_unit_at 误报 [1,10]，拖拽落在卡片上无效。
    结论：要拖，先把商店收起来。require_shop_open 记的相反结论是把「开局弹窗压暗
    整屏」误当成「收起态拖不动」了。
    """
    st = ensure_shop_closed(dev, tries=tries)
    if st != "closed":
        raise RuntimeError(f"商店未能收起(state={st})，整备区会被挡住，已中止操作")
    return True


def require_shop_open(dev, tries: int = 3):
    """展开商店（买卡、看牌面时才需要）。

    保留这个函数只为一件事：买卡前得展开商店（tools/shop.py 那条链路）。
    它**不是**拖拽前置条件——拖拽前置是 require_shop_closed。
    """
    for _ in range(tries):
        if _ensure_shop_open(dev, tries=1):
            return True
        import time as _t
        _t.sleep(0.9)
    raise RuntimeError("商店未能展开，买卡会失败，已中止")


# ---- 部署三步手势（实测硬规则，改这里不要改文档）----
AFFINE = dict(ax=(173.75, 128.75, -23.333), ay=(706.875, 9.375, -63.333))

LATTICE_JSON = Path(__file__).resolve().parent.parent / "docs/maps/M_sand01_dev/lattice.json"

def cell_xy(k: int, j: int, affine: dict | None = None):
    a = affine or AFFINE
    ax, ay = a["ax"], a["ay"]
    return (ax[0] + ax[1] * k + ax[2] * j, ay[0] + ay[1] * k + ay[2] * j)

def lattice_cell_xy(k: int, j: int, path: str | Path | None = None):
    """按格网参数算格心：origin + (k+0.5)u + (j+0.5)v，入参是格号，返回设备坐标。"""
    import json
    p = json.loads(Path(path or LATTICE_JSON).read_text(encoding="utf-8"))
    ox, oy = p["origin_bl"]
    ux, uy = p["u"]
    vx, vy = p["v"]
    x = ox + (k + 0.5) * ux + (j + 0.5) * vx
    y = oy + (k + 0.5) * uy + (j + 0.5) * vy
    return (round(x, 1), round(1080 - y, 1))


# ---- 层数据（点角法标出来的一整层格网）----
MAP_DIR = Path(__file__).resolve().parent.parent / "docs/maps/M_sand01_dev"
LAYER_FILES = {
    "ground": MAP_DIR / "ground_cells.json",
    "high": MAP_DIR / "high_cells.json",
}

_cache: dict = {}


def load_layer(layer: str = "ground", path: str | Path | None = None):
    """读一层格网（ground/high），带缓存。"""
    import json
    p = Path(path) if path else LAYER_FILES[layer]
    key = str(p)
    if key not in _cache:
        _cache[key] = json.loads(p.read_text(encoding="utf-8"))
    return _cache[key]


def cell_center(layer: str, k: int, j: int, path: str | Path | None = None):
    """取某层某格的格心（设备坐标）。"""
    for c in load_layer(layer, path)["cells"]:
        if c["k"] == k and c["j"] == j:
            return (float(c["center"][0]), float(c["center"][1]))
    raise KeyError(f"{layer} 层没有 ({k},{j})")



def _assert_shop_closed(png_path):
    """扫描前必须关商店，否则格子里的东西认不出来。"""
    from core import screens
    st = screens.shop_state(_img(png_path).astype(np.uint8))
    if st == "open":
        raise RuntimeError("商店还开着，先 ensure_shop_closed 再扫描")
    return st


def bench_slots(layer: str = "high", path: str | Path | None = None,
                nature: str = "bench_unit"):
    """整备区各格的格心，按 x 从左到右排。"""
    doc = load_layer(layer, path)
    slots = [(c["k"], c["j"], float(c["center"][0]), float(c["center"][1]))
             for c in doc["cells"] if c["nature"] == nature]
    return sorted(slots, key=lambda t: t[2])


def bench_units_cols(png_path, ytop: int = 450, ybot: int = 965, x_pad: int = 55,
                     thresh: int = 75, min_px: int = 1800):
    """按列在整备区找手牌，返回 [(k, j, cx, cy)]，按 x 从左到右。

    为什么不继续用 bench_units_px 的连通块：手牌会叠成两排（实测一排 y≈830、
    另一排 y≈533），相邻两张牌会被黏成一块（出现过 w=285 的合并块），数出来
    3 张而实际 5 张。格子的 x 是标定死的，按列切开就不会粘。
    """
    import numpy as _np
    a = _img(png_path).astype(_np.int16)
    g = a.mean(axis=2)
    out = []
    for k, j, cx, _cy in bench_slots("high"):
        x0, x1 = int(cx - x_pad), int(cx + x_pad)
        col = g[ytop:ybot, max(0, x0):x1]
        if col.size == 0:
            continue
        m = col < thresh
        if int(m.sum()) < min_px:
            continue
        ys, xs = _np.nonzero(m)
        out.append((k, j, float(max(0, x0) + xs.mean()), float(ytop + ys.mean())))
    return out


CARD_W = 185          # 单张手牌宽度（实测 170~192）
CARD_PITCH = 157      # 相邻两张牌的中心间距（实测 155~157）


def bench_badge_slots(png_path, band=(760, 1010), xrange=(660, 1720), pitch=145.0):
    """用手牌干员头顶的**等级徽章**（深底白字的 ①）定位每个干员，返回 [(cx, cy, w, h)]。

    为什么换这条路（2026-12-09）：整备区里站着的干员互相贴得很近，按「暗像素连通块」
    切会粘连/漏检（实测 6 个人只切出 4 块，且高度 132~215 乱跳）。而每人头顶都有且
    只有一个等级徽章，徽章之间间距固定（实测 157px），比连通块稳得多。

    实测几何：徽章 37×37、深色底 < 95、面积 ≈1200；干员身体中心 ≈ 徽章中心右移 55、下移 20。
    """
    import numpy as _np

    try:
        import cv2
    except Exception:
        return []

    img = _img(png_path).astype(_np.uint8)
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    y0, y1 = band
    x0, x1 = xrange
    if g.shape[0] <= y0 or g.shape[1] <= x0:
        return []
    y1 = min(y1, g.shape[0])
    x1 = min(x1, g.shape[1])
    sub = g[y0:y1, x0:x1]
    if sub.size == 0:
        return []
    dark = (sub < 95).astype(_np.uint8)
    n, _lab, stats, _cent = cv2.connectedComponentsWithStats(dark, 8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if not (30 <= w <= 46 and 30 <= h <= 46 and area > 900):
            continue
        bx, by = x0 + x + w // 2, y0 + y + h // 2
        # 徽章在左上角，抓取点要往下落进躯干：实测 badge_y+60 抓空（landing=None）、
        # badge_y+90 才拖得动（px≈2500~5000）。
        out.append((float(bx + 55), float(by + 90), float(w), float(h)))
    # 去重：同一个徽章有时会被拆成两块（相邻卡位差 ~147，簇内 <60 视为同一个）
    out.sort(key=lambda t: t[0])
    merged = []
    for it in out:
        if merged and it[0] - merged[-1][0] < pitch * 0.4:
            continue
        merged.append(it)
    # 只留「最下面那一行」：手牌永远在屏幕最下方，场上干员的徽章都在它上面。
    if not merged:
        return []
    rows = {}
    for it in merged:
        key = int(round(it[1] / 25.0))
        rows.setdefault(key, []).append(it)
    hand_row = max(rows.values(), key=lambda r: max(x[1] for x in r))
    return sorted(hand_row, key=lambda t: t[0])


def bench_units_px(png_path, band=(800, 1065), xrange=(700, 1660),
                   thresh: int = 75, min_area: int = 3000, min_h: int = 60,
                   split: bool = True):
    """在整备区里用像素直接找手牌，返回按 x 从左到右的 [(cx, cy, w, h)]（已拆粘连）。

    坐标口径（实测 2026-12-08，**只在商店收起态调用**）：
    - 手牌只在屏幕右下那块：x 1150~1620、y 760~965。
    - band 上界不能再往上放：y 450~760 那段是**棋盘上的干员**，全扫会把站着的人
      当成手牌（实测返回过 (1131, 689) 这种，是地图上的干员，抓它必然失败）。
    - 相邻两张牌会黏成一块（见过 w=670 连成 4 张、h=372 跨两排），所以 split=True
      时按 CARD_W 切列、h>240 时切两行，输出单张牌的中心点。

    商店展开态不要在整备区拖拽（牌被卡牌盖住），先 ensure_shop_closed 再调它。
    """
    import numpy as _np
    try:
        import cv2
    except Exception:                       # 没装 cv2 就退化成整体质心
        cv2 = None
    a = _img(png_path).astype(_np.int16)
    y0, y1 = band
    x0, x1 = xrange
    g = a[y0:y1, x0:x1].mean(axis=2)
    m = (g < thresh).astype(_np.uint8)
    if cv2 is None:
        ys, xs = _np.nonzero(m)
        if len(xs) < min_area:
            return []
        return [(float(xs.mean() + x0), float(ys.mean() + y0),
                 int(xs.max() - xs.min()), int(ys.max() - ys.min()))]
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, _np.ones((5, 5), _np.uint8))
    n, _lab, stats, cent = cv2.connectedComponentsWithStats(m, 8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area < min_area or h < min_h:
            continue
        if w > 900:                         # 连到整行了，不是牌
            continue
        if w / max(h, 1) > 4.5:             # 太扁，是地图上的横条
            continue
        if split and (w > 220 or h > 240):
            rows = 2 if h > 240 else 1
            cols = max(1, int(round(w / CARD_PITCH + 0.3)))
            for r in range(rows):
                ry = y0 + y + h * (r + 0.5) / rows
                for c in range(cols):
                    rx = x0 + x + w * (c + 0.5) / cols
                    out.append((float(rx), float(ry), int(w / cols), int(h / rows)))
            continue
        out.append((float(cent[i][0] + x0), float(cent[i][1] + y0), int(w), int(h)))
    return sorted(out)



def landing_error(before_png, after_png, target, win: int = 150):
    """量落点误差：两帧在目标格附近做差，取最大差异块的质心与目标的偏移。"""
    import numpy as np
    from PIL import Image
    a = np.asarray(Image.open(before_png).convert("RGB"), dtype=np.int16)
    b = np.asarray(Image.open(after_png).convert("RGB"), dtype=np.int16)
    d = np.abs(a - b).sum(axis=2)
    tx, ty = int(target[0]), int(target[1])
    y0, y1 = max(0, ty - win), min(d.shape[0], ty + win)
    x0, x1 = max(0, tx - win), min(d.shape[1], tx + win)
    sub = d[y0:y1, x0:x1]
    if sub.max() < 40:
        return None
    mask = sub > max(60, int(sub.max() * 0.5))
    ys, xs = np.nonzero(mask)
    cx = x0 + xs.mean()
    cy = y0 + ys.mean()
    return {"blob": (round(cx, 1), round(cy, 1)),
            "dx": round(cx - target[0], 1), "dy": round(cy - target[1], 1),
            "px": int(mask.sum())}


def deploy(dev, slot: int, k: int, j: int, layer: str = "ground",
           facing: str = "right", grab_dy: int = -25,
           shot_dir="shots/deploy", use_gesture: bool = False):
    """放一个干员：关商店 → 从整备区第 slot 个位置抓起 → 拖到地面层 (k,j) 格心 → 定朝向。

    slot 是整备区从左数第几个（0 起）。
    返回 dict：target/landing/shop/before/after。
    """
    import time
    sd = Path(shot_dir)
    sd.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%H%M%S")
    tag = f"{layer}-{k}-{j}-{stamp}"
    before = sd / f"{tag}-0_before.png"
    after = sd / f"{tag}-1_placed.png"

    shop = ensure_shop_closed(dev)
    if shop != "closed":
        raise RuntimeError(f"商店未能收起（shop={shop}），此时落点会偏，已中止拖拽")

    slots = bench_slots("high")
    if slot >= len(slots):
        raise IndexError(f"整备区只有 {len(slots)} 个位置，没有第 {slot} 个")
    _sk, _sj, sx, sy = slots[slot]
    tx, ty = cell_center(layer, k, j)
    dev.capture_png(before)

    start = (int(sx), int(sy + grab_dy))
    end = (int(tx), int(ty))
    if use_gesture:
        from core.touch import drag_gesture
        drag_gesture(*start, *end, hold_ms=400, steps=14, step_ms=30,
                     release_wait_ms=250).execute(dev)
    else:
        dev.drag_dd(*start, *end, 1400)
    time.sleep(0.9)
    dev.capture_png(after)
    d = {"right": (1, 0), "left": (-1, 0), "up": (0, -1), "down": (0, 1)}[facing]
    if use_gesture:
        from core.touch import drag_gesture
        drag_gesture(int(tx), int(ty), int(tx + d[0] * 120), int(ty + d[1] * 120),
                     hold_ms=120, steps=10, step_ms=28, release_wait_ms=150).execute(dev)
    else:
        dev.drag_dd(int(tx), int(ty), int(tx + d[0] * 120), int(ty + d[1] * 120), 700)
    time.sleep(0.7)

    return {"slot": slot, "start": start, "target": end, "layer": layer,
            "facing": facing, "shop": shop,
            "landing": landing_error(before, after, end),
            "before": str(before), "after": str(after)}


GATE_REF = (536.68, 620.75)     # 标定帧 shots/cl1.png 上的蓝门质心
GATE_AREA_REF = None            # 首次用量时从标定帧读，容忍 ±12%


def check_scale(png_path="shots/cl1.png", ref=None):
    """当前帧是不是标定时的尺度。返回 dict(ok/area/ratio/scale/dx/dy)。

    商店展开=放大：实测青色面积 15375→25548（1.66 倍，线性 ≈1.29）。
    所以开店态下用平移去补是错的，只能先关店，回到 1.0 倍尺度再落子。
    """
    global GATE_AREA_REF
    ref_img = load(ref or "shots/cl1.png")
    if GATE_AREA_REF is None:
        GATE_AREA_REF = gate_area(ref_img)
    cur_img = load(png_path)
    area = gate_area(cur_img)
    g = gate_cell(cur_img)
    # 不在战斗/整备画面（菜单、结算、断线）时根本没有蓝门：给个明确的 ok=False，
    # 不要往下算 diff——坐标入口必须先能回答"我现在该不该补偏移"。
    if not area or g is None or not GATE_AREA_REF:
        return {"ok": False, "why": "no_gate", "area": area or 0,
                "ratio": 0.0, "scale": 1.0, "dx": 0.0, "dy": 0.0}
    # 基准用常量 GATE_REF，不用 ref 图的实时检测：
    # ref 图上再跑一次 gate_cell 会被别的青色块带偏，算出来的 dx/dy 能让
    # cell_pt 直接落到屏幕外（实测 dy=+210 → y=1121）。cell_center 本来就是
    # 标定帧坐标系，所以平移基准只能是标定帧那个常量。
    dx = round(g[0] - GATE_REF[0], 1)
    dy = round(g[1] - GATE_REF[1], 1)
    ratio = area / float(GATE_AREA_REF)
    sane = abs(dx) <= 120 and abs(dy) <= 120 and abs(ratio - 1.0) <= 0.25
    return {"ok": sane,
            "why": "ok" if sane else "drift",
            "area": area, "ratio": round(ratio, 2),
            "scale": round(ratio ** 0.5, 3),
            "dx": dx, "dy": dy}


def settle(dev, tries: int = 3):
    """量相机偏移：截图 + 比蓝门。不改商店开关（展开/收起由调用方负责）。"""
    import time
    shot = "shots/_settle.png"
    st = {"ok": False, "dx": 0.0, "dy": 0.0, "scale": 1.0, "why": "no_frame"}
    for _ in range(tries):
        dev.capture_png(shot)
        try:
            st = check_scale(shot)
        except Exception:
            st = {"ok": False, "dx": 0.0, "dy": 0.0, "scale": 1.0, "why": "check_failed"}
        if st.get("ok"):
            return shot, st
        dev.back()
        time.sleep(0.6)
    dev.capture_png(shot)
    return shot, st


def camera_offset(png_path, gate_ref=(536.68, 620.75)):
    """镜头相对标定帧的平移量（用左上蓝门当基准）。"""
    g = gate_cell(load(png_path))
    return (g[0] - gate_ref[0], g[1] - gate_ref[1])


def _offset(st: dict) -> tuple[float, float]:
    """镜头平移量：只有 check_scale 判定可信时才补，否则归零。

    蓝门质心会被选中干员的攻击范围框污染，此时 dx/dy 是假的；
    宁可当成没平移（基准帧 = 标定帧），也不要带着错误偏移去落子。
    """
    if not st.get("ok"):
        return (0.0, 0.0)
    return (float(st.get("dx") or 0.0), float(st.get("dy") or 0.0))


def bench_unit_at(png_path, cx, cy):
    """整备位 (cx,cy) 上有没有干员。空切片会出 NaN，这里当"没有"处理。"""
    import numpy as _np
    from PIL import Image
    a = _np.asarray(Image.open(png_path).convert("RGB"), dtype=_np.float32)
    win = a[max(0, cy - 175):cy - 10, cx - 50:cx + 50]
    if win.size == 0:
        return False
    s = float(win.std())
    return bool(_np.isfinite(s) and s > 55)


def _img(png_path):
    """读成 int16 的 RGB 数组，给 unit_at / _dark_px 用。"""
    import numpy as _np
    from PIL import Image
    return _np.asarray(Image.open(png_path).convert("RGB"), dtype=_np.int16)


def _dark_px(png_path, cx, cy, pad: int = 70):
    """格子附近暗像素数（装备有实体时会很大，空位接近 0）。"""
    import numpy as _np
    from PIL import Image
    im = _np.asarray(Image.open(png_path).convert("RGB"), dtype=_np.int16)
    g = im[max(0, cy - pad):cy + pad, max(0, cx - pad):cx + pad].mean(axis=2)
    return int((g < 70).sum())


def _ensure_shop_open(dev, tries: int = 2):
    """展开商店：整备区只有在商店展开时才可拖动。"""
    import time
    from pathlib import Path
    for _ in range(tries):
        shot = "shots/_shopstate.png"
        dev.capture_png(shot)
        import numpy as np
        from PIL import Image
        a = np.asarray(Image.open(shot).convert("L")).astype(int)
        # 卡片区（屏幕下方 62%~86%）是否已有卡牌：暗色大块
        band = a[int(a.shape[0] * 0.66):int(a.shape[0] * 0.84)]
        if (band < 95).mean() > 0.25:
            return True
        dev.tap(1740, 790)
        time.sleep(1.5)
    return False


def _landed(land, min_px: int = 700, max_off: int = 110):
    """落子成功判定：差异块够大 **且** 质心就在目标格附近。

    px>1500 这条硬线是误判来源：新干员站在已有干员旁边时 diff 只有 1193，
    但落子是成功的（之后「剩余可放置角色」确实减了）。所以改成双条件——
    面积够、偏移小，两条都满足才算放上去了。
    """
    if not land:
        return False
    if abs(land["dx"]) > max_off or abs(land["dy"]) > max_off:
        return False
    return land["px"] > min_px


GRAB_DY = -30          # 整备位格心落在脚底，抓干员要往上挪一点才抓得住身体


def _drag_place(dev, png, start_xy, k: int, j: int, layer: str, facing: str,
                shot_dir, st, off, slot_k: int = 0, n_live: int = 0,
                by: str = "slot", grab_dy: int = GRAB_DY):
    """place/equip 的公共尾巴：抓 → 拖到格心 → 定朝向 → 量落点误差。

    grab_dy 只对「格心当起点」有用（格心落在脚底，要往上挪才抓到身体）。
    起点已经是像素质心时传 0，别再往上飘。
    """
    import time
    sx, sy = int(start_xy[0]), int(start_xy[1] + grab_dy)
    tx, ty = cell_pt(png, layer, k, j)

    Path(shot_dir).mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%H%M%S")
    before = f"{shot_dir}/{layer}-{k}-{j}-{stamp}-0.png"
    after = f"{shot_dir}/{layer}-{k}-{j}-{stamp}-1.png"
    dev.capture_png(before)
    drag_from_px(dev, png, (sx, sy), layer, k, j)   # 起点=像素身体，终点=格心
    time.sleep(0.9)
    dev.capture_png(f"{shot_dir}/{layer}-{k}-{j}-{stamp}-mid.png")
    if facing_push is not None and facing:
        facing_push(dev, png, layer, k, j, facing)  # 第二段：落子 + 定朝向
    time.sleep(1.1)
    dev.capture_png(after)
    land = landing_error(before, after, (tx, ty))
    return {"slot": slot_k,
            "pick": {"by": by, "n": n_live, "xy": [sx, sy]},
            "start": [sx, sy], "target": [tx, ty],
            "offset": [round(off[0], 1), round(off[1], 1)], "scale": st,
            "landing": land,
            "on_tile": _landed(land)}


def place(dev, k: int, j: int, layer: str = "ground", slot: str | int = "auto",
          facing: str = "right", shot_dir="shots/deploy",
          nature: str = "bench_unit", grab=None):
    """一步到位放置：settle → 挑整备位 → 拖到格心 → 定朝向 → 量落点误差。

    挑位规则（实测）：
    - 传 `grab=(x,y)` 最稳——直接用 bench_units_px 的像素质心。整备区那排会随
      布局在 y≈780~910 之间漂，格心 y=910 经常只是脚底下的木板，抓不住人。
    - 不传时先试 bench_slots 的格心 + bench_unit_at；一格都对不上再退到
      bench_units_px 的深色连通块。
    nature="bench_unit" 放干员；nature="bench_equip" 放装备（按暗像素判有没有货）。
    """
    require_shop_closed(dev)   # 实测：收起态整备区才可见、格心才对得上
    png, st = settle(dev)
    off = _offset(st)

    if grab is not None:
        return _drag_place(dev, png, (int(grab[0]), int(grab[1])), k, j,
                           layer, facing, shot_dir, st, off,
                           slot_k=-1, n_live=1, by="grab", grab_dy=0)

    slots = bench_slots("high", nature=nature)
    xy_of = {s[0]: (int(s[2] + off[0]), int(s[3] + off[1])) for s in slots}
    if nature == "bench_equip":
        live = [kk for kk in xy_of if _dark_px(png, *xy_of[kk]) > 1200]
    else:
        live = [kk for kk in xy_of if bench_unit_at(png, *xy_of[kk])]

    if not live and nature == "bench_unit":
        px = bench_units_px(png)
        if not px:
            raise RuntimeError("整备区没有干员可放")
        return _drag_place(dev, png, (int(px[0][0]), int(px[0][1])), k, j,
                           layer, facing, shot_dir, st, off,
                           slot_k=0, n_live=len(px), by="px")
    if not live:
        raise RuntimeError(f"整备区没有可用的 {nature}")

    if slot == "auto":
        pick_k = live[0]
    else:
        if int(slot) not in live:
            raise ValueError(f"整备区 k={slot} 这一位没东西；有东西的 k={live}")
        pick_k = int(slot)
    return _drag_place(dev, png, xy_of[pick_k], k, j, layer, facing, shot_dir,
                       st, off, slot_k=pick_k, n_live=len(live), by="slot")


# ── 定位铁律的唯一入口：游戏动作必须经由下面三个函数，参数只能是 (layer,k,j) ──
def cell_pt(png_path, layer: str, k: int, j: int):
    """返回该格中心的屏幕坐标（已叠加可信的镜头偏移）。全模块唯一的坐标来源。"""
    st = check_scale(png_path)
    ox, oy = _offset(st)
    x, y = cell_center(layer, k, j)
    return int(x + ox), int(y + oy)


def facing_push(dev, png_path, layer: str, k: int, j: int, facing: str = "right"):
    """第二段手势：从落点格心朝某方向推 120px，落子并定朝向。

    起点永远是 cell_pt(最后一段会松手落子)；终点只是方向向量，不是另一个坐标。
    """
    d = {"right": (1, 0), "left": (-1, 0), "up": (0, -1), "down": (0, 1)}[facing]
    x, y = cell_pt(png_path, layer, k, j)
    dev.drag_dd(x, y, x + d[0] * 120, y + d[1] * 120, 700)
    return (x, y), facing


def drag_between(dev, png_path, src_layer: str, src, dst_layer: str, dst,
                 ms: int = 1400):
    """跨层拖拽：起点、终点各自由所属层的格心决定。"""
    ax, ay = cell_pt(png_path, src_layer, src[0], src[1])
    bx, by = cell_pt(png_path, dst_layer, dst[0], dst[1])
    dev.drag_dd(ax, ay, bx, by, ms)
    return ((ax, ay), (bx, by))


def drag_from_px(dev, png_path, start_xy, dst_layer: str, k: int, j: int,
                 ms: int = 1400):
    """起点是像素（整备区干员的实际身体位置），终点仍是格心。

    整备区的"格子"只在标定帧里对得上，实战里干员站的位置随商店展开/收起变，
    所以起点必须从当帧像素读，终点继续守铁律走 cell_pt。
    """
    bx, by = cell_pt(png_path, dst_layer, k, j)
    dev.drag_dd(int(start_xy[0]), int(start_xy[1]), bx, by, ms)
    return ((int(start_xy[0]), int(start_xy[1])), (bx, by))


REPLACE_BTN_BAND = (1090, 835, 1310, 905)   # 替换框左卡片的红色按钮带
EQUIP_LIMIT = {"巨大的丑东西": 4}           # 槽位上限，默认 2


def _red_center(img, band):
    """在给定矩形里找红色块的质心。"""
    x0, y0, x1, y1 = band
    r, g, b = img[:, :, 0], img[:, :, 1], img[:, :, 2]
    m = (r > 140) & (r - g > 70) & (r - b > 70)
    mm = np.zeros_like(m)
    mm[y0:y1, x0:x1] = m[y0:y1, x0:x1]
    c = _centroid(mm, min_px=500)
    return (round(c[0]), round(c[1])) if c else None


def replace_dialog_button(png_path):
    """装备已满时会弹出替换框；返回左卡片「销毁并替换」按钮中心，没框返回 None。"""
    return _red_center(_img(png_path), REPLACE_BTN_BAND)


def click_replace(dev, png_path, shot_dir="shots/deploy", tag="replace"):
    """点红按钮两下：第一下选中卡片，第二下确认销毁替换。"""
    btn = replace_dialog_button(png_path)
    if not btn:
        return {"ok": False, "why": "没有替换框"}
    Path(shot_dir).mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%H%M%S")
    for i in range(2):
        dev.tap(int(btn[0]), int(btn[1]))
        time.sleep(0.7)
    out = f"{shot_dir}/{tag}-{stamp}.png"
    dev.capture_png(out)
    return {"ok": True, "btn": btn, "after": out,
            "still_open": replace_dialog_button(out) is not None}


def tap_ui(dev, xy):
    """点 UI 按钮（不是格子）。仅用于面板里的固定按钮，例如「出售」。"""
    dev.tap(int(xy[0]), int(xy[1]))
    return (int(xy[0]), int(xy[1]))


def tap_cell(dev, png_path, layer: str, k: int, j: int):
    """点某个格子的中心。"""
    x, y = cell_pt(png_path, layer, k, j)
    dev.tap(x, y)
    return (x, y)


def drag_cell(dev, png_path, layer: str, src, dst, ms: int = 1400):
    """从 src 格中心拖到 dst 格中心；src/dst 都是 (k, j)。"""
    ax, ay = cell_pt(png_path, layer, src[0], src[1])
    bx, by = cell_pt(png_path, layer, dst[0], dst[1])
    dev.drag_dd(ax, ay, bx, by, ms)
    return ((ax, ay), (bx, by))


SELL_BTN = (1100, 495)          # 默认值；实际用 find_sell_button 现找


def equip(dev, k: int, j: int, layer: str = "ground", slot: str | int = "auto",
          shot_dir="shots/equip", nature: str = "bench_equip", grab=None):
    """装备：抓起整备区的块，拖到地面上 (k,j) 的干员身上就结束（装备没有朝向）。

    grab=(x,y) 直接给像素起点（bench_units_px 的质心）最稳——整备区那排会随
    布局上下漂，格心经常只是脚底下的木板。
    nature 默认 bench_equip（抓装备）；传 bench_unit 就是「放干员但不指定朝向」。
    slot 给整备区第几列（k），只有 bench_equip 里存在的 k 才合法。
    """
    import time
    require_shop_closed(dev)   # 实测：收起态整备区才可见、格心才对得上
    png, st = settle(dev)
    off = _offset(st)

    if grab is not None:
        sx, sy = int(grab[0]), int(grab[1])
        _k, _sj = -1, -1
        via_px = True
    else:
        slots = bench_slots("high", nature=nature)
        if slot == "auto":
            _k, _sj, cx, cy = max(
                slots, key=lambda s: _dark_px(png, int(s[2] + off[0]), int(s[3] + off[1])))
        else:
            hit = [s for s in slots if s[0] == int(slot)]
            if not hit:
                raise ValueError(
                    f"整备区没有 k={slot} 的 {nature} 位；可选 k={[s[0] for s in slots]}")
            _k, _sj, cx, cy = hit[0]
        # 规矩：所有操作一律以格子中心为定位
        sx, sy = cell_pt(png, "high", _k, _sj)
        via_px = False

    tx, ty = cell_pt(png, layer, k, j)

    Path(shot_dir).mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%H%M%S")
    before = f"{shot_dir}/eq-{k}-{j}-{stamp}-0.png"
    after = f"{shot_dir}/eq-{k}-{j}-{stamp}-1.png"
    dev.capture_png(before)
    if via_px:
        drag_from_px(dev, png, (sx, sy), layer, k, j)   # 起点是像素身体
    else:
        drag_between(dev, png, "high", (_k, _sj), layer, (k, j))   # 只能一段：装备没有朝向
    time.sleep(1.0)
    shot2 = f"{shot_dir}/equip-{k}-{j}-{stamp}-1.png"
    dev.capture_png(shot2)
    filled = replace_dialog_button(shot2)       # 装备栏满 → 走替换分支
    if filled:
        click_replace(dev, shot2, shot_dir=shot_dir, tag=f"equip-{k}-{j}-{stamp}")
    time.sleep(1.2)
    dev.capture_png(after)
    land = landing_error(before, after, (tx, ty))
    ok = bool(land and land["px"] > 1500)
    if not ok:
        clear_grab(dev)          # 没放下→牌还粘手上，必须清掉
    return {"slot": _k, "start": [sx, sy], "target": [tx, ty],
            "offset": [round(off[0], 1), round(off[1], 1)], "scale": st,
            "landing": land,
            "replaced": filled is not None,
            "on_tile": ok,
            "before": before, "after": after}


def find_sell_button(img: np.ndarray, band=(900, 330, 1320, 640)):
    """在选中干员的面板里找黄色「出售」按钮：亮黄块里最靠右的那块。"""
    r, g, b = img[:, :, 0], img[:, :, 1], img[:, :, 2]
    m = (r > 195) & (g > 140) & (b < 110) & (r - b > 110)
    x0, y0, x1, y1 = band
    mm = np.zeros_like(m)
    mm[y0:y1, x0:x1] = m[y0:y1, x0:x1]
    c = _centroid(mm, min_px=800)
    return (round(c[0], 1), round(c[1], 1)) if c else None


def equip_slots(layer: str = "high"):
    """装备整备区各格格心，按 x 从左到右。"""
    return bench_slots(layer, nature="bench_equip")


def equip_old(dev, k: int, j: int, slot: int = 0, layer: str = "ground",
          shot_dir="shots/equip"):
    """旧版（抓格心、单段拖拽），已被上面的 equip() 取代，留作对照。"""
    import time
    png, st = settle(dev)
    off = _offset(st)
    eq = equip_slots("high")[slot]
    sx, sy = int(eq[2] + off[0]), int(eq[3] + off[1])
    tx, ty = cell_center(layer, k, j)
    tx, ty = int(tx + off[0]), int(ty + off[1])
    Path(shot_dir).mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%H%M%S")
    before = f"{shot_dir}/eq-{k}-{j}-{stamp}-0.png"
    after = f"{shot_dir}/eq-{k}-{j}-{stamp}-1.png"
    dev.capture_png(before)
    dev.drag_dd(sx, sy, tx, ty, 1400)     # 装备只需一段：没有朝向
    time.sleep(1.0)
    dev.capture_png(after)
    return {"equip_slot": slot, "start": [sx, sy], "target": [tx, ty],
            "offset": [round(off[0], 1), round(off[1], 1)],
            "landing": landing_error(before, after, (tx, ty)), "on_tile": landing_error(before, after, (tx, ty))["px"] > 1500}


def unit_at(img: np.ndarray, cx: int, cy: int, pad: int = 90):
    """在格心附近找干员身体：取最暗的连通块质心（干员有黑边和黑色等级牌）。"""
    sub = img[max(0, cy - pad - 60):cy + pad, max(0, cx - pad):cx + pad]
    g = sub.mean(axis=2)
    m = g < 70
    if m.sum() < 120:
        return None
    ys, xs = np.nonzero(m)
    return (int(cx - pad + xs.mean()), int(max(0, cy - pad - 60) + ys.mean()))


def _sell_btn(png):
    """在干员面板里找「出售」按钮，返回 (x, y)；找不到给 None。

    面板弹出时出售按钮是一块亮黄色圆角方块，实测落在 (899~1051, 365~461)，
    质心约 (976,414)。旧版拿「全屏上半部分所有黄像素的均值」当按钮位置，会同时
    吃掉右上金币、LEVEL 图标和准备就绪的描边，算出来的点根本不在按钮上——
    点了不卖、面板不关，验收里表现为 ok=False 而 why=None。
    这里只在候选带里找亮黄块，取面积最大的连通域质心。
    """
    import numpy as _np
    from PIL import Image
    a = _np.asarray(Image.open(png).convert("RGB")).astype(_np.int16)
    r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    m = (r > 195) & (g > 140) & (b < 110) & (r - b > 110)
    band = _np.zeros_like(m)
    band[320:520, 860:1100] = True
    m = m & band
    if m.sum() < 2000:
        return None
    try:
        import cv2
        n, _lab, stats, cent = cv2.connectedComponentsWithStats(m.astype(_np.uint8), 8)
        best, bi = 0, -1
        for i in range(1, n):
            if int(stats[i][4]) > best:
                best, bi = int(stats[i][4]), i
        if bi < 0:
            return None
        return (int(cent[bi][0]), int(cent[bi][1]))
    except Exception:
        ys, xs = _np.nonzero(m)
        return (int(xs.mean()), int(ys.mean()))


def sell(dev, k=None, j=None, layer="ground", pos=None, shot_dir="shots/sell"):
    """点开干员面板再点「出售」。pos=(x,y) 给整备区或任意屏幕位置用。"""
    import time
    from pathlib import Path
    require_shop_closed(dev)   # 实测：收起态整备区才可见、格心才对得上
    Path(shot_dir).mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%H%M%S")
    pre = f"{shot_dir}/sel-{stamp}-0_pre.png"
    dev.capture_png(pre)
    if pos is None:
        x, y = cell_pt(pre, layer, k, j)
    else:
        x, y = pos
    x, y = int(x), int(y)
    tap_ui(dev, (x, y))
    time.sleep(1.1)
    shot = f"{shot_dir}/sel-{stamp}-1_panel.png"
    dev.capture_png(shot)
    btn = _sell_btn(shot)
    if btn is None:
        return {"ok": False, "why": "no_sell_button", "at": [x, y], "shot": shot}
    tap_ui(dev, (int(btn[0]), int(btn[1])))
    time.sleep(1.4)
    after = f"{shot_dir}/sel-{stamp}-2_after.png"
    dev.capture_png(after)
    gone = _sell_btn(after) is None
    return {"ok": bool(gone), "btn": btn, "at": [x, y], "panel_closed": gone, "shot": after}


def deploy_legacy(dev, start_xy, k: int, j: int, facing: str = "right",
                  affine: dict | None = None, shot_dir="shots/deploy"):
    """放置干员：1) 关商店 2) 从卡片拖到收起态格心 3) 再拖一次定朝向。

    facing: right/left/up/down（+x/-x/-y/+y，只看屏幕方向）
    返回 dict：cell/facing/shop/before/after 截图路径。
    """
    import time
    from pathlib import Path
    sd = Path(shot_dir)
    sd.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%H%M%S")
    before = sd / f"{k}-{j}-{stamp}-0_closed.png"
    after = sd / f"{k}-{j}-{stamp}-1_placed.png"

    shop = require_shop_closed(dev)       # 强制：商店没收起就不拖（收不起来会抛错）
    dev.capture_png(before)               # 收起态留证：卡片起点必须从这张图读
    cx, cy = lattice_cell_xy(k, j) if (affine is None and LATTICE_JSON.exists()) else cell_xy(k, j, affine)
    dev.drag_dd(int(start_xy[0]), int(start_xy[1]), int(cx), int(cy), 1400)
    time.sleep(0.8)
    d = {"right": (1, 0), "left": (-1, 0), "up": (0, -1), "down": (0, 1)}[facing]
    dev.drag_dd(int(cx), int(cy), int(cx + d[0] * 130), int(cy + d[1] * 130), 700)
    time.sleep(0.8)
    dev.capture_png(after)
    return {"cell": (cx, cy), "facing": facing, "shop": shop,
            "before": str(before), "after": str(after)}


def replace(dev, k: int, j: int, layer: str = "ground", facing: str = "right",
            shot_dir="shots/replace", back_slot: int = 10):
    """把场上 (k,j) 的干员收回整备区第 back_slot 格，再用 place() 放回原位。

    改朝向必须走这条路：直接在场上拖干员不会改变朝向，只有重新部署才会。
    """
    import time
    require_shop_closed(dev)   # 实测：收起态整备区才可见、格心才对得上
    png, st = settle(dev)
    drag_between(dev, png, layer, (k, j), "high", (back_slot, 1))
    time.sleep(1.0)
    return place(dev, k, j, layer=layer, slot=back_slot, facing=facing,
                 shot_dir=shot_dir)


def sell_at(dev, x: int, y: int, above: bool = True, dy: int = 150,
            shot_dir="shots/sell"):
    """单击 (x,y) 的干员，再点它的「出售」按钮。

    场上干员：出售在右上角（above=False 时用 dx 偏移）。
    整备区干员：出售在正上方（above=True）。
    """
    import time
    from pathlib import Path
    require_shop_closed(dev)
    Path(shot_dir).mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%H%M%S")
    before = f"{shot_dir}/sat-{x}-{y}-{stamp}-0.png"
    after = f"{shot_dir}/sat-{x}-{y}-{stamp}-1.png"
    dev.capture_png(before)
    dev.tap(x, y)
    time.sleep(1.0)
    dev.capture_png(f"{shot_dir}/_sel2-{stamp}.png")
    if above:
        dev.tap(x, y - dy)
    else:
        dev.tap(x + 57, y + 128)
    time.sleep(1.3)
    dev.capture_png(after)
    return {"ok": True, "before": before, "after": after}

# ── 整备区（下场待放的干员）识别 ─────────────────────────────────────────────
# 实测几何：干员**站在木板台上**，脚底 y≈755、身体中心 y≈700；台子左端 x≈250，
# 到 x≈1300 就出画（再往右是岩石/崖壁，投影会骗人）。之前按「6 个固定槽位
# x=805..1551 / y=910」找，那其实是商店卡牌那一行，空手也报 6 人 → 无限 place。
# 现在用「列投影 }: 在 y 690..765 这条腿带里，人形是连续的一段暗列，之间有空缝。
HAND_BAND = (820, 940)   # 实测手牌人形在 y 820~940（腿带），690~765 那一段是空木板
HAND_X = (250, 1760)   # 手牌会靠右排（只有 2~3 人时站在 x≈1400~1600），左边留到 250 兜底
HAND_GRAB_Y = 880   # 取腿带中点；实测抓到木板上会被当成点击、抓到头部会弹详情


def hand_units(png):
    """整备区里的干员：返回 [(grab_x, grab_y, w, h)]，按 x 从左到右。"""
    from core import vision
    img = vision._load(png) if isinstance(png, str) else png
    y0, y1 = HAND_BAND
    x0, x1 = HAND_X
    g = img[y0:y1, x0:x1].mean(axis=2)
    col = (g < 95).sum(axis=0)
    runs, cur, last = [], None, -10 ** 9
    for i, v in enumerate(col):
        if v >= 12:
            if cur is None:
                cur = i
            last = i
        elif cur is not None and i - last > 22:
            if last - cur >= 40:
                runs.append((x0 + cur, x0 + last))
            cur = None
    if cur is not None and last - cur >= 40:
        runs.append((x0 + cur, x0 + last))
    out = []
    for a, b in runs:
        cx = (a + b) / 2.0
        out.append((float(cx), float(HAND_GRAB_Y), float(b - a), float(y1 - y0)))
    out.sort(key=lambda t: t[0])
    return out
