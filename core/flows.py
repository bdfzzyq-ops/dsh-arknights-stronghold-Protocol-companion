# -*- coding: utf-8 -*-
"""卫戍协议的「非战斗」操作流程：开一局、过开局三步、展开商店、买卡、准备就绪。

铁律：这一层只允许出现 calib 点号路径（`screens.hf.xxx`）与 screens 判定，
代码里不写裸像素——坐标一律从 core/calib.json 取，标定值只改 JSON。
战斗内的落子/装备/替换/出售走 core/battle.py 的格子通道。

用法（一切游戏操作都从这里进，不要手搓 tap）：
    python -m core.flows --serial 127.0.0.1:16384 lobby2battle
    python -m core.flows --serial 127.0.0.1:16384 enter-sim --level 1
    python -m core.flows --serial 127.0.0.1:16384 prep --strategy 0
    python -m core.flows --serial 127.0.0.1:16384 shop --open
    python -m core.flows --serial 127.0.0.1:16384 buy --idx 1
    python -m core.flows --serial 127.0.0.1:16384 ready
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core import grid, policy, screens   # noqa: E402
from core.battle import load             # noqa: E402

SHOTS = ROOT / "shots"
CALIB = grid.load()


def _pt(dotted: str):
    xy = grid.resolve_xy(CALIB, dotted)
    if xy is None:
        raise KeyError(f"calib 里没有 {dotted}，先跑 tools/patch_calib_hf.py")
    return xy


_LAST_FRAME = {"png": None, "ts": 0.0}


_FG = {"ts": 0.0}


def keep_foreground(force: bool = False):
    """把 MuMu 窗口顶到前台。

    2026-12-10 实测：MuMu 窗口一旦不在前台，游戏主循环会被挂起——休整期倒计时不走、
    「准备就绪」点了没反应，看起来像程序点不动，其实是游戏压根没在跑。每 45 秒顶一次。
    """
    import os as _os
    if _os.environ.get("WS_NO_FG"):
        return
    if not force and time.time() - _FG["ts"] < 45:
        return
    _FG["ts"] = time.time()
    try:
        import ctypes
        u = ctypes.windll.user32
        found = []
        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def cb(hwnd, _):
            n = u.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                u.GetWindowTextW(hwnd, buf, n + 1)
                t = buf.value
                # 只顶「设备」窗口：MuMuNxMain 是启动器，顶它没用，游戏窗口照样被挂起
                if ("MuMu" in t and ("设备" in t or "安卓" in t or "Arknights" in t
                                     or "明日方舟" in t)):
                    found.append(hwnd)
            return True
        u.EnumWindows(cb, 0)
        for h in found:
            u.ShowWindow(h, 9)          # SW_RESTORE
            u.SetForegroundWindow(h)
    except Exception as e:
        print(f"  [fg] 置顶失败 {e}", flush=True)


def _snap(dev, tag: str, allow_stale: float = 25.0) -> str:
    """截一帧。screencap 在 MuMu 上会偶发卡 40s 级，卡住时**用上一帧顶着**，
    让整趟流程走完，而不是整局卡死（这一条是 2026-12-10 反复「点了没反应」的根因）。
    """
    SHOTS.mkdir(exist_ok=True)
    p = SHOTS / f"flow-{time.strftime('%H%M%S')}-{tag}.png"
    try:
        dev.capture_png(p)
        _LAST_FRAME["png"], _LAST_FRAME["ts"] = str(p), time.time()
        return str(p)
    except Exception as e:
        age = time.time() - _LAST_FRAME["ts"]
        if _LAST_FRAME["png"] and age <= allow_stale:
            print(f"  [snap] 截图失败({type(e).__name__})，用 {age:.0f}s 前的帧顶替", flush=True)
            return _LAST_FRAME["png"]
        raise


DETAIL_BOX = (0, 180, 560, 520)      # 干员详情面板左侧信息区（设备坐标）
CARD_NAME_BOX = (78, 995, 1042)       # 牌面「名字行」：x 半宽, y 起, y 止
CARD_NAME_HALF = 90                   # 拼图时每片取 x±90
CARD_NAME_SCALE = 4                   # 拼图放大倍数（4 倍够读，5 倍无增益）
SHOP_CARD_Y = 888                    # 点商店卡片的 y（卡面下半截：选中 / 再点=确认购买）
SELECT_CANCEL_XY = (967, 43)         # 顶部「休息一下」状态条：撤选专用，点了不改游戏内容
SHOP_CONFIRM_Y = 1000                # 选中卡片后「确认购买」按钮的 y


def _ocr_detail(png):
    """把左侧详情面板 OCR 成结构化字段（纯读，不点屏幕）。"""
    import re

    import numpy as np
    from PIL import Image

    from core import policy, vision

    img = vision._load(png)
    x0, y0, x1, y1 = DETAIL_BOX
    im = Image.fromarray(img[y0:y1, x0:x1])
    im = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
    rows = vision.ocr_region(np.asarray(im), (0, 0, im.width, im.height))

    num = re.compile(r"(\d+)")
    # 游戏里 0 常被渲染成圈形字形，OCR 出来是 ○/〇/O，不当成 0 就永远读不到 0 值
    zero_ish = str.maketrans({"○": "0", "〇": "0", "O": "0", "o": "0", "０": "0"})
    out = {"name": None, "kind": None, "atk": None, "def": None, "res": None,
           "block": None, "bonds": [], "shot": png,
           "raw": [(r["text"] or "").strip() for r in rows]}
    for r in rows:
        t = (r["text"] or "").replace(" ", "").strip()
        if not t:
            continue
        tn = t.translate(zero_ish)
        for key, alts in (("atk", ("攻击",)), ("def", ("防御",)),
                          ("res", ("法抗",)), ("block", ("阻挡",))):
            if any(a in t for a in alts) and out[key] is None:
                m = num.search(tn)
                if m:
                    out[key] = int(m.group(1))
                elif "0" in tn:
                    out[key] = 0
        if out["name"] is None and 2 <= len(t) <= 6 \
                and all("\u4e00" <= ch <= "\u9fff" for ch in t) \
                and not any(a in t for a in ("攻击", "防御", "法抗", "阻挡", "费用")):
            # 先按干员查，查不到再按装备查——装备牌（如「盟约之币」）不是干员，
            # 只查 unit_by_name 会让整张装备牌认不出来，plan 就没法给它定价。
            kind, rec = policy.classify_card(t)
            if rec:
                out["name"] = t
                out["kind"] = kind
        bid = policy.bond_id_of(t) if 2 <= len(t) <= 6 else None
        if bid and bid not in out["bonds"]:
            out["bonds"].append(bid)
    return out


def read_unit_detail(dev, xy, shot_dir="shots/detail"):
    """点一下干员，把左侧详情面板 OCR 出来。

    为什么走这条：卡面上的字（谢拉格/坚守/角峰）太小，rapidocr 放大 4 倍也只
    读得出「NO INFO」；但详情面板的字大，名字/攻击/防御/法抗/阻挡/盟约全读得出。
    点开不会买也不会卖，安全。

    返回 {name, atk, def, res, block, bonds, shot, raw}。
    """
    from pathlib import Path

    Path(shot_dir).mkdir(parents=True, exist_ok=True)
    x, y = int(xy[0]), int(xy[1])
    dev.tap(x, y)
    time.sleep(1.0)
    png = f"{shot_dir}/panel-{x}-{y}.png"
    dev.capture_png(png)
    return _ocr_detail(png)


def state(dev):
    """当前界面：(Screen, 置信度)。"""
    png = _snap(dev, "state")
    sc, score, _xy, _top = screens.detect(load(png))
    return sc, score


def read_state(dev, round_no=None, cards=True, money=None):
    """一屏读完战场状态。

    round_no 由调用方维护：回合数不从画面 OCR（模板只有 6，缺 1~5、7+），
    进局置 1，每次 battle_ready 成功后 +1。
    money 也由调用方维护（policy.income_of(round) 减掉本回合花销）。模板不全时
    digits 读不出数字会返回 None，这时用调用方给的值兜底——绝不把 None 当 0。

    cards=True 时读商店每张卡的牌面（纯读，不点开），产出 state["store"]（plan 靠它下单）。
    一张约 2.5 秒（OCR 瓶颈），同一回合同一卡位只认一次（_CARD_INFO 缓存）。
    """
    from core import battle, digits, vision, screens as sc
    png = _snap(dev, "state")
    img = vision._load(png)
    st = {"png": png, "round": round_no}
    for key, fn in (("money", lambda: digits.read_number(img, "money")),
                    ("shop", lambda: sc.shop_state(img)),
                    ("slots", lambda: vision.shop_slots(img)),
                    ("stock", lambda: hand_slots_filled(png))):
        try:
            st[key] = fn()
        except Exception as e:
            st[key] = None
            st.setdefault("errors", {})[key] = str(e)
    if st.get("money") is None and money is not None:
        st["money"] = int(money)
        st.setdefault("notes", []).append("money_from_bookkeeping")

    # 商店展开时整备区被卡片挡住，bench_units_px 会把商店卡认成手牌，所以只在
    # 收店状态下读手牌；展开态 bench 记空，plan 就不会排出假的 place。
    st["bench"] = ([{"x": round(s[0]), "y": round(s[1])} for s in (st.get("stock") or [])]
                   if st.get("shop") == "closed" else [])
    # 场上干员按自己的记账走：board_occupied 只能知道「哪格有人」，不知道是谁，
    # 而 policy 要用名字数阻挡/对空/奶。名字来自每次 place 成功时的出队记录。
    st["deployed"] = list(DEPLOYED)
    try:
        _occ = set(board_occupied(dev, png=png)) | set(_BOARD)
        st["board"] = sorted(_occ)
        st["free"] = [c for c in ground_pool()
                      if c not in set(st["board"]) and c not in bad_tiles()]
    except Exception as e:
        st["board"] = []
        st["free"] = []
        st.setdefault("errors", {})["board"] = str(e)
    # policy 需要的两个量：场上人数、可部署上限（bot.js 的 deployCap / allChess().length）
    try:
        st["on_board"] = len(st.get("board") or [])
        st["deploy_cap"] = DEPLOY_CAP          # 部署上限：开局 8，UI 上「剩余可放置角色」按此递减
        st.setdefault("level", STATE_LEVEL[0])
        st["level_cost"] = UPGRADE_PRICE.get(int(st["level"] or 1))
    except Exception:
        st.setdefault("on_board", 0)
    st["store"] = []
    if cards and st.get("shop") == "open":
        try:
            st["store"] = scan_store(dev, round_no=round_no)
        except Exception as e:
            st.setdefault("errors", {})["store"] = str(e)
    return st


_CARD_INFO: dict = {}          # (round_no, x) -> {name, kind, bonds}  同回合只认一次


GROUND_DARK = 2000          # 地面格站着干员时 battle._dark_px(pad=60) 的下限（空地为 0~1786）


STAGE_ID = "act3autochess_m01"

# 我们**自己**记的场上占格：像素判占用在小人身上不可靠（浅色干员测不出），
# 而每个 place 成功的 (k,j) 是确定的，用它当真相源。
_BOARD: set = set()
_PLACE_FAIL_STREAK = 0      # 连续落空次数
_NO_PLACE_PASSES = 0        # 连着几趟一个都没放上去（用来判断「摆满了」）
_READY_BLOCKS = 0           # 这一趟 ready 被门禁拦了几次（拦满 2 次就放行，防死锁）


def _lineup_score(st):
    """阵容分 = 每格路线分之和 + 8×激活盟约数。"""
    try:
        from core import layout as _ly
        cells = st.get("board") or []
        sc = sum(_ly.score_cell(k, j) for (k, j) in cells)
        bonds = len(st.get("bonds") or [])
        return round(sc + 8 * bonds, 1)
    except Exception:
        return 0.0


def _pending_upgrade(st, money):
    """还有没有「买得起、且比场上最弱那格强 +6」的卡；装备用 equip_value 折算。

    返回那张卡（会被塞上 score）或 None。None = 阵容已到当前能到的最优。
    """
    try:
        from core import layout as _ly, policy as _pol
        store = st.get("store") or []
        if not store:
            return None
        board = st.get("board") or []
        worst = min((_ly.score_cell(k, j) for (k, j) in board), default=0.0)
        for it in store:
            cost = int(it.get("cost") or 0)
            if cost > int(money):
                continue
            if str(it.get("kind")) == "equip":
                if globals().get("_NO_EQUIP"):
                    continue          # 装备已满：本局不再考虑装备，否则会死在「买不进又非买不可」
                sc = float(_pol.equip_value(it.get("name"), cost))
            else:
                sc = float(it.get("score") or 0)
            if sc >= worst + 6:
                it["score"] = sc
                return it
        return None
    except Exception:
        return None


def ground_pool(round_no: int | None = None) -> list[tuple[int, int]]:
    """可站人的地面格。

    **静态口径**（`User said (m06267)`：每张图可放/不可放基本不变，只有 boss 关会变）：
    以服务端 `deployTiles.<mode>.melee` 为准，映射到屏幕格后与本仓标定的
    `ground_cells.json` 取交集（标定只覆盖画面里看得见的那一块）。
    boss 关（≥14 回合）自动切 bossLeft 变体。
    """
    from core import layout
    doc_cells = {(c["k"], c["j"]) for c in battle_cells_ground()}
    # 没显式传回合时用当前回合（autoplay 每趟会写 _CUR_ROUND）：
    # 第 14 回合是 boss 场，可站格按 bossLeft 算。
    round_no = round_no if round_no is not None else globals().get("_CUR_ROUND")
    mode = layout.boss_mode(round_no)
    melee, _ranged, _changed = layout.deploy_cells(STAGE_ID, mode)
    static = {tuple(c) for c in melee}
    if static:
        inter = static & doc_cells
        if inter:
            return sorted(inter)
        # **不要回退到 static**：bossLeft/bossRight 的坐标是服务端另一套行列口径，
        # 换出来的 (k,j) 会跑出画面（实测 j=-2、k=9 这类），拿它落子必然全失败。
        # 宁可只用标定过的地面格——那是从画面上量出来的，一定在棋盘里。
        return sorted(doc_cells or static)
    return sorted(doc_cells)


def battle_cells_ground():
    """标定出来的地面格清单（原始 nature == ground，退到 unknown）。"""
    from core import battle
    doc = battle.load_layer("ground")
    cells = [c for c in doc["cells"] if c.get("nature") == "ground"]
    if not cells:
        cells = [c for c in doc["cells"] if c.get("nature") == "unknown"]
    return cells


def high_pool(round_no: int | None = None) -> list[tuple[int, int]]:
    """仅远程可站的高台格；普通关为空（boss 关才有 rangedOnly）。"""
    from core import layout
    mode = layout.boss_mode(round_no)
    _melee, ranged, _changed = layout.deploy_cells(STAGE_ID, mode)
    return sorted({tuple(c) for c in ranged})


def board_occupied(dev, png=None, dark: int = GROUND_DARK) -> list[tuple[int, int]]:
    """场上哪些地面格站着干员。

    判据用 `battle._dark_px(pad=60) > GROUND_DARK`。别用 bench_unit_at（那是整备区判据，
    挪到地面满屏误报），也别用 unit_at（门槛只有 120，格线阴影就够，空格也返回坐标）。
    """
    from core import battle
    png = png or _snap(dev, "board")
    out = []
    for k, j in ground_pool():
        try:
            x, y = battle.cell_center("ground", k, j)
        except Exception:
            continue
        # y>870 是整备区那排小人站的地方，不是战场；不排掉就会把「手上的人」
        # 当成「场上的人」，从而把真正能放的格子全判成占用（(5,4)(5,5)(5,6) 就是这么来的）。
        if y > 870:
            continue
        try:
            if battle._dark_px(png, int(x), int(y), pad=60) > dark:
                out.append((k, j))
        except Exception:
            continue
    return out


_FAIL_TRIES: dict = {}

BAD_TILES_FILE = Path(__file__).resolve().parent.parent / "assets" / "data" / "deploy_bad_tiles.json"
_bad_cache: set | None = None


def bad_tiles() -> set[tuple[int, int]]:
    """放不上去的格（比如被木箱/栅栏占住的 (6,6)(7,6)(8,6)）。一次踩坑永久拉黑。"""
    global _bad_cache
    if _bad_cache is None:
        try:
            raw = json.loads(BAD_TILES_FILE.read_text(encoding="utf-8"))
            _bad_cache = {(int(a), int(b)) for a, b in raw}
        except Exception:
            _bad_cache = set()
    return _bad_cache


def mark_bad_tile(k: int, j: int) -> None:
    """**不再写盘**。

    地图可放/不可放是静态的（`User said (m06267)`：只有 boss 关会变），
    运行期拉黑只会把整张图拉空——实测 13 个可站格被拉到 11 个，直接死锁。
    这里只留个计数方便看日志，不再影响 `bad_tiles()`。
    """
    _FAIL_TRIES[(int(k), int(j))] = _FAIL_TRIES.get((int(k), int(j)), 0) + 1


def free_ground(dev, png=None, occupied=None) -> list[tuple[int, int]]:
    """还没站人的地面格，按「靠上（j 大）优先」排序——敌人从上方走廊来。

    额外剔除踩过坑的格（BAD_TILES），并且**同一列优先**：实测 (4,j)/(5,j)/(9,j)/(10,j)
    这几列是沙地可站，(6,6)(7,6)(8,6) 被木箱栅栏占住、放上去必被拒。
    """
    occ = set(occupied if occupied is not None else board_occupied(dev, png=png))
    bad = bad_tiles()
    good = [c for c in ground_pool() if c not in occ and c not in bad]
    good.sort(key=lambda t: (-t[1], t[0]))
    return good


def place_at(dev, sx: int, sy: int, k: int, j: int, grab_dy: int = -60,
             push: int = 120, shot_dir="shots/place"):
    """把整备区 (sx,sy) 的干员拖到地面格 (k,j)，两段手势：先落到格心，再推一下定朝向。

    起点用整备区里干员的实际质心（bench_units_px 给的那组坐标），不是固定槽位——
    商店开合会让整备区上下移动，固定槽位坐标会点空。

    grab_dy=-60 是实测值：质心 y 落在干员的脚/影子上，直接按质心抓会点空
    （2026-12-09 实测 grab_dy=-30 时 landing=None 完全没拖动，-60 时 px≈4500 正常落下）。
    """
    from core import battle
    Path(shot_dir).mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%H%M%S")
    tx, ty = battle.cell_center("ground", k, j)
    before = f"{shot_dir}/p-{k}-{j}-{stamp}-0.png"
    after = f"{shot_dir}/p-{k}-{j}-{stamp}-1.png"
    dev.capture_png(before)
    dev.drag_dd(int(sx), int(sy + grab_dy), int(tx), int(ty), 1400)
    time.sleep(0.8)
    dev.drag_dd(int(tx), int(ty), int(tx + push), int(ty), 700)
    time.sleep(0.9)
    dev.capture_png(after)
    land = battle.landing_error(before, after, (int(tx), int(ty)))
    return {"slot_xy": [int(sx), int(sy)], "target": [int(tx), int(ty)],
            "landing": land,
            # 判据用战斗模块里已经定好的 _landed（面积 + 偏移双条件），
            # 不要自己写 px>1500 —— 那条老硬线在「新干员贴着已有干员放」时会误报失败。
            "on_tile": bool(land and battle._landed(land)),
            "before": before, "after": after}


HAND_SLOT_X0 = 827.0      # **最左边**那个手牌槽位的 x（设备坐标）
HAND_SLOT_PITCH = 149.6   # 槽位间距（与 lattice 的 bench_unit 步长一致）
HAND_SLOT_N = 6           # 实际看得见的槽位数（右边被「收起」面板挡住）
# 手牌那一排在竖直方向的候选带（**商店收起态**实测手牌身体中心 y≈850）。
# 别往上取到 y<810：那一带会被左侧「干员详情」面板与「升级」面板的深色盖住，
# 会把左边几个槽位误判成有人（2026-12-09 实测：详情面板一打开，10 个槽位全亮）。
HAND_BANDS = ((815, 905), (900, 985))
HAND_DARK_RATIO = 0.22     # 槽位里有人的判据（实测有人 0.34~0.59，空槽 0.07~0.13）
HAND_GRAB_Y = 860.0        # 商店收起态下手牌干员的身体中心行（统一抓这里）


def hand_slot_x(i: float) -> float:
    """第 i 个手牌槽位的 x；i=0 是**最左边**那个，往右递增。

    2026-12-09 实测校正：手牌槽位固定不动（`User said (m04341)`/`(m04538)`），
    但锚点在**左端**而不是右端。三组样本都落在同一条网格上：
      3 人 827/977/1126、5 人 827/977/1126/1276/1425、6 人 827…1575，
    即 `x = 827 + 149.6 * i`。之前按右对齐（1575 - 149.6i）解释，才会出现
    「人数一少就整体漂移」的假象。
    """
    return HAND_SLOT_X0 + HAND_SLOT_PITCH * float(i)


def snap_to_slots(x: float, tol: float = 45.0):
    """把检测到的 x 吸附到最近的槽位号；偏离超过 tol 返回 None（不是真槽位）。"""
    i = round((HAND_SLOT_X0 - float(x)) / HAND_SLOT_PITCH)
    if not (0 <= i < HAND_SLOT_N):
        return None
    if abs(hand_slot_x(i) - float(x)) > tol:
        return None
    return int(i)


def equip_full_toast(png) -> bool:
    """画面底部那条橙色提示「装备已满，无法继续购买装备」。

    装备槽满了以后继续买装备全是白买：钱不扣、卡不消失、每趟都弹这条 toast，
    还会把「剩余资金」记账带偏。位置固定在 y 733~790、x 700~1310。
    """
    try:
        from core import vision as _v
        img = _v._load(png)
        h, w = img.shape[:2]          # 分辨率无关：按 1920×1080 的比例换算
        box = img[int(h * 0.678):int(h * 0.732), int(w * 0.365):int(w * 0.682)]
        r, g, b = box[:, :, 0].astype(int), box[:, :, 1].astype(int), box[:, :, 2].astype(int)
        orange = (r > 170) & (g > 70) & (g < 165) & (b < 80)
        return float(orange.mean()) > 0.12
    except Exception:
        return False


def ensure_hand_visible(dev, tries=3):
    """把商店收起来，直到手牌区真的能被采样到。

    比 `ensure_shop(dev,"closed")` 可靠：`shop_state` 在这几个画面会误判，
    导致开店/收店来回切，随后点「准备就绪」的坐标落在开合动画上被吞（实测连点 4 次全废）。
    这里不看商店状态，只看**手牌能不能读到**——读到就是收着的。
    """
    for i in range(max(1, tries)):
        png = _snap(dev, "hand_vis")
        if hand_slots_filled(png):
            return True
        tap_key(dev, "screens.hf.shop_toggle", 1.6)
    return bool(hand_slots_filled(_snap(dev, "hand_vis2")))


def hand_slots_filled(png, thresh: float = HAND_DARK_RATIO):
    """**只在商店收起态**调用：逐槽位采样判断有没有干员，返回 [(slot, x, 抓取y)]，x 从左到右。

    为什么按槽位采样而不是找连通块：手牌是固定槽位、右对齐（`User said (m04341)`），
    而人物互相贴得很近，连通块会粘连（6 人只切出 3~4 块）。按槽位采样一格一格判，
    既不会粘连，也能直接算出「第几个槽位有人」，抓取坐标天然对齐。
    商店展开时手牌会被卡牌盖住，槽位 6~9 会误判成有人，所以必须先收店。
    """
    import numpy as np

    from core import vision

    img = vision._load(png)
    # 手牌 = 整备区那排**格子的格心**，直接拿地图数据里的 cell 中心，不要自己猜 y
    # （`User said (m04590)`: 直接互动格子中心包能抓到）。x 用的是 lattice 里的
    # bench_unit 格心（k=5..10 → x≈805/956/1105/1254/1402/1551, y=910）。
    from core import battle
    cells = [c for c in battle.bench_slots("high") if c[2] >= 780]
    out = []
    # y 不是常数：商店收起时实测会落在 809 / 860 / 910 三档（跟镜头/商店高度有关），
    # 只按 y=910 采样会漏掉整排人 → 误判「手上没牌」→ 点了准备就绪，干员被销毁。
    for _k, _j, cx, cy in cells:
        cx_i = int(round(cx))
        _hit = None
        for _dy in (0, -50, -101, 50):
            _cy = int(round(cy)) + _dy
            _patch = img[max(0, _cy - 40):_cy + 40, max(0, cx_i - 26):cx_i + 26]
            if _patch.size == 0:
                continue
            if (_patch.mean(axis=2) < 90).mean() >= thresh:
                _hit = _cy
                break
        if _hit is None:
            continue
        cy_i = _hit
        patch = img[max(0, cy_i - 40):cy_i + 40, max(0, cx_i - 26):cx_i + 26]
        if patch.size == 0:
            continue
        g = patch.mean(axis=2)
        if float((g < 90).mean()) >= thresh:
            out.append((cx, cy))
    # 槽位固定、取走不位移；有空位就跳过，不做「必须从 0 连续」的假设。
    return [(float(x), float(y), 60.0, 120.0) for x, y in sorted(out, key=lambda t: t[0])]


def stock(dev, png=None):
    """收店态下整备区里都有什么：(png, units, equips)，units 按 x 从左到右。

    **手牌是固定槽位、右对齐、不会自己位移**（`User said (m04341)`）；游戏内部再按
    「先等级、再名称」排序（`policy.sort_hand` 复刻了这条规则）。
    手牌区里只有干员，没有独立装备实体；干员卡下方的两个小格是装备槽，
    拖装备槽会弹「销毁」，所以 `equips` 恒空。

    返回到 units 每项仍是 (cx, cy, w, h)，cy 已经是**身体中心**，`place_at` 传 grab_dy=0 即可。
    """
    from core import battle
    png = png or _snap(dev, "stock")
    # 整备区识别：看干员站在木板台上的「腿带列投影」（battle.hand_units）。
    # 旧的「6 个固定槽位」其实是商店卡牌行，空手也报 6 人 → 无限 place，已废弃。
    units = battle.hand_units(png)
    if False:
        # 兜底：槽位采样没结果（多半是商店开着/画面在动）时回到连通块切分。
        # 但连通块会把右下角 LEVEL / 展开 这些 UI 图标也当成"人"（实测空手也报 2 个、
        # x 还跑到 1630），所以只收「落在卡牌行、尺寸像一张牌」的块。
        try:
            blocks = [b for b in battle.bench_units_px(png)
                      if abs(float(b[1]) - 910.0) <= 70 and float(b[3]) >= 150 and float(b[2]) >= 110]
            # 连通块给的是被脚下影子拉低的质心，换算成身体中心再交出去，
            # 保证两种来源的 cy 语义一致（place_at 一律 grab_dy=0）。
            units = sorted([(float(x), float(y) - 0.42 * float(h), float(w), float(h))
                            for x, y, w, h in blocks], key=lambda t: t[0])
        except Exception:
            units = []
    return png, units, []


def inspect_hand(dev, x: int, y: int, shot_dir="shots/inspect", cancel: bool = True):
    """点开整备区 (x,y) 的手牌看它是什么，读完撤选。手牌上没有名字可读，只能这样认。

    (x,y) 传手牌检测块的**身体中心**（cy - 0.42h），不是块中心——块中心被脚下影子拉低了。
    """
    Path(shot_dir).mkdir(parents=True, exist_ok=True)
    dev.tap(int(x), int(y))
    time.sleep(0.9)
    png = f"{shot_dir}/hand-{int(x)}-{int(y)}.png"
    dev.capture_png(png)
    out = _ocr_detail(png)
    if cancel:
        cancel_select(dev)
    from core import policy
    kind, rec = policy.classify_card(out.get("name") or "")
    out.update({"ok": True, "x": int(x), "y": int(y), "kind": kind,
                "canon": (rec or {}).get("name"), "shot": png})
    return out


HAND_Q: list[dict] = []          # 整备区手牌队列（从左到右），每项 {name, kind}
DEPLOYED: list[str] = []         # 场上干员名字（我们自己记账，供 policy 数阻挡/对空/奶）


def hand_sync(dev, learn: bool = True):
    """把手牌队列和画面对齐：数量对不上就重新认一遍（每个牌点开一次）。

    为什么要自己记账：手牌上没有名字，商店卡位才有。买进来的是什么我们自己知道，
    所以买的时候追加、上场/装备的时候出队；只有「进局时手里已经有牌」这种开局
    情况才需要真的点开认一次。
    """
    png, units, _eq = stock(dev)
    units = sorted(units, key=lambda u: u[0])
    if len(HAND_Q) == len(units):
        return HAND_Q
    if not learn:
        return HAND_Q
    HAND_Q.clear()
    for ux, uy, _w, uh in units:
        info = inspect_hand(dev, int(ux), int(uy - uh * 0.42))
        name = info.get("canon") or info.get("name") or "?"
        HAND_Q.append({"name": name, "kind": info.get("kind")})
    return HAND_Q


def hand_take(kind: str):
    """从队列里取出第一张指定类型的牌，返回 (队列下标, 牌信息)。"""
    for i, it in enumerate(HAND_Q):
        if it.get("kind") == kind:
            return i, it
    return None, None


def tap_key(dev, dotted: str, wait: float = 1.2):
    """按 calib 点号路径点一下，回 (x, y)。"""
    x, y = _pt(dotted)
    dev.tap(x, y)
    time.sleep(wait)
    return x, y


# ---------------- 大厅 → 难度页 ----------------
def enter_sim(dev, level: int = 1, tries: int = 4):
    """大厅点「独立模拟」→ 难度页滚到第 level 档 → 「开始模拟」。

    level 从 1（最简单）数；列表默认停在最近一次选的档位，所以先滚到底再往上找。
    """
    sc, _ = state(dev)
    if sc.name == "DIFF":
        pass                                  # 已经在难度页
    else:
        tap_key(dev, "screens.hf.solo_entry", 2.5)
        sc, _ = state(dev)
        if sc.name != "DIFF":
            raise RuntimeError(f"点「独立模拟」后不在难度页（screens={sc.name}）")

    # 滚到底（等级 1、2 都在底部），再去「开始模拟」
    for _ in range(3):
        tap_key(dev, "screens.hf.diff_list_down", 0.5)
    tap_key(dev, "screens.hf.diff_start", 3.0)
    return {"level": level, "screens": state(dev)[0].name}


# ---------------- 开局三步 ----------------
def prep_ready(dev):
    """1/3「确认本局信息」→ 点「准备就绪」文字中心。点右侧小图标会直接退出这一局。"""
    tap_key(dev, "screens.hf.prep_ready", 2.0)
    return {"screens": state(dev)[0].name}


def pick_strategy(dev, idx: int = 0):
    """2/3「选择策略」→ 点第 idx 张卡 → 点「确认选择」。"""
    cards = CALIB["screens"]["hf"]["prep_cards"]
    if not 0 <= idx < len(cards):
        raise IndexError(f"策略卡只有 {len(cards)} 张一排，收到 idx={idx}")
    x, y = cards[idx]
    dev.tap(int(x), int(y))
    time.sleep(1.2)
    tap_key(dev, "screens.hf.prep_confirm", 1.6)
    return {"idx": idx, "screens": state(dev)[0].name}


def wait_battle(dev, timeout: float = 90.0):
    """等倒计时/加载走完，直到进入战场（rest 或 battle）。"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        sc, score = state(dev)
        if sc.name in ("BATTLE_REST", "BATTLE"):
            return {"screens": sc.name, "score": round(score, 3),
                    "sec": round(time.time() - t0, 1)}
        time.sleep(4.0)
    raise TimeoutError(f"{timeout}s 内没进战场（最后 screens={sc.name}）")


# ---------------- 战场：商店 / 买卡 / 就绪 ----------------
def shop_toggle(dev):
    """展开/收起商店（右下角），返回 'open' / 'closed' / None。"""
    tap_key(dev, "screens.hf.shop_toggle", 1.5)
    png = _snap(dev, "shop")
    return screens.shop_state(load(png))


def ensure_shop(dev, want: str = "closed", tries: int = 4):
    """把商店弄成 want 状态。先读状态，**只在读准时**才点——读不出（None）就等，别瞎点。

    2026-12-09 实测教训：`shop_state` 偶发返回 None（模板 miss），老实现把 None 当成
    「不是 closed」直接点一下，结果把「已收起」点成「展开」，来回翻车。改成 None 只重读。
    """
    st = None
    for _ in range(tries):
        png = _snap(dev, "shop")
        st = screens.shop_state(load(png))
        if st == want:
            return st
        if st is None:                 # 读不准：等一帧再看，不点
            time.sleep(0.8)
            continue
        tap_key(dev, "screens.hf.shop_toggle", 1.5)
        time.sleep(0.4)
    png = _snap(dev, "shop")
    st = screens.shop_state(load(png))
    if st != want:
        raise RuntimeError(f"商店没能变成 {want}（现在 {st}）")
    return st


def _shop_live(dev, shot_dir="shots/buy"):
    """当前商店哪些槽有卡。返回 (live_xs, shot)。"""
    from pathlib import Path

    from core import vision

    Path(shot_dir).mkdir(parents=True, exist_ok=True)
    shot = f"{shot_dir}/_shop_scan.png"
    dev.capture_png(shot)
    live = [s["x"] for s in vision.shop_slots(shot) if s["has_card"]]
    return live, shot


def cancel_select(dev, wait: float = 0.6):
    """撤掉卡片选中态：点屏幕最上方的「休息一下」。

    为什么点这里：它是状态条，点了不会改变任何游戏内容；而点棋盘可能误放人、
    点商店其它卡可能误买、点「准备就绪」会直接开打。这是唯一保证安全的落点。
    """
    dev.tap(*SELECT_CANCEL_XY)
    time.sleep(wait)
    return SELECT_CANCEL_XY


def inspect_card(dev, idx: int = 0, shot_dir="shots/inspect", cancel: bool = True):
    """点开商店第 idx 张卡看它是什么（**不买**，钱不会扣），读完自动撤选。

    点一次卡是「选中」：左侧弹详情面板、卡片底下出现「确认购买」。
    详情面板的字够大，OCR 读得出名字/攻击/防御/法抗/阻挡/盟约 ——
    卡面上的小字读不出，所以「这张卡是谁」只能靠这一步。
    读完必须撤选，否则面板会一直挡着下一次读。
    """
    from pathlib import Path

    Path(shot_dir).mkdir(parents=True, exist_ok=True)
    live, _ = _shop_live(dev, shot_dir)
    if not live:
        return {"ok": False, "why": "no_cards"}
    if idx >= len(live):
        return {"ok": False, "why": "idx_out_of_range", "cards": live}
    x = int(live[idx])
    dev.tap(x, SHOP_CARD_Y)
    time.sleep(0.9)
    png = f"{shot_dir}/card-{idx}-{x}.png"
    dev.capture_png(png)
    out = _ocr_detail(png)
    if cancel:
        cancel_select(dev)
    out.update({"ok": True, "idx": idx, "x": x, "shot": png})
    return out


def _norm_card_name(raw: str):
    """把 OCR 出来的字串对齐到干员库，返回 (正名, 种类) 或 (None, None)。

    牌面名字偶尔会粘上职业图标残字（「入灰喉」），所以查库不中时从头逐个丢字再查。
    """
    from core import policy

    t = "".join(ch for ch in (raw or "") if "\u4e00" <= ch <= "\u9fff")
    if len(t) < 2:
        return None, None
    for cut in range(0, min(3, len(t) - 1)):
        k, rec = policy.classify_card(t[cut:])
        if rec:
            return (rec.get("name") or t[cut:]), k
    return None, None


def read_card_names(png, xs):
    """一次 OCR 读出多个卡位的名字，返回 {x: name}。

    做法：把每张卡底部「名字行」竖着拼成一张长图，一次推理出全部名字。
    实测稳态 ~1.3 秒读 4 张（逐张调 ocr_region 要 ~2.5 秒/张 = 10 秒），
    休整期只有 ~25 秒，省下来的是能多买一张卡的时间。
    拼图顺序固定、每片等高，所以 OCR 框的纵坐标直接整除片高就是卡序号。
    """
    import numpy as np
    from PIL import Image

    from core import vision

    img = vision._load(png)
    _hw, y0, y1 = CARD_NAME_BOX
    hw = CARD_NAME_HALF
    sc = CARD_NAME_SCALE
    h = (y1 - y0) * sc
    crops = []
    for x in xs:
        x = int(x)
        c = img[y0:y1, x - hw:x + hw]
        if c.shape[0] == 0 or c.shape[1] == 0:
            crops.append(np.zeros((h, hw * 2 * sc, 3), np.uint8))
            continue
        crops.append(np.asarray(
            Image.fromarray(c).resize((hw * 2 * sc, h), Image.LANCZOS)))
    if not crops:
        return {}
    stack = np.vstack(crops)
    res, _ = vision._ocr()(stack)
    picked = {}
    for box, text, conf in (res or []):
        top = min(p[1] for p in box)
        idx = int(top // h)
        if not (0 <= idx < len(xs)) or idx in picked:
            continue
        name, _kind = _norm_card_name(text)
        if name:
            picked[idx] = name
    return {int(xs[i]): n for i, n in picked.items()}


def read_card_face(png, x):
    """单张卡位读名字（保留给调试用；批量请用 read_card_names）。"""
    from core import policy, vision

    name = read_card_names(png, [x]).get(int(x))
    kind, rec = policy.classify_card(name) if name else (None, None)
    bond = None
    if rec and rec.get("bonds"):
        bond = rec["bonds"][0]
    return {"name": name, "kind": kind, "bond": bond, "raw": [name] if name else []}


def scan_store(dev, round_no=None, png=None, shot_dir="shots/inspect"):
    """把商店每张卡认出来，产出 plan 能吃的 store 列表（纯读牌面，不点屏）。

    每条 {idx, x, name, kind, cost, bonds}；认不出的 name 为 None（plan 给 0 分）。
    直接读当前这张截图，不再每张单独截图。
    """
    from core import policy, vision

    if png is None:
        png = _snap(dev, "store")
    slots = [s for s in vision.shop_slots(png) if s["has_card"]]
    xs = [int(s["x"]) for s in slots]
    names = read_card_names(png, xs)
    out = []
    for i, x in enumerate(xs):
        name = names.get(x)
        kind, rec = policy.classify_card(name) if name else (None, None)
        price = rec.get("price") if rec else None
        bonds = [rec["bonds"][0]] if (rec and rec.get("bonds")) else []
        out.append({"idx": i, "x": x, "name": name,
                    "kind": kind,
                    "cost": int(price) if price is not None else 3,
                    "bonds": bonds})
    return out


def buy_at(dev, x: int, wait: float = 1.5):
    """对着某个卡位坐标双击买下（x 选自 scan_store 的 x）。

    为什么按坐标不按 idx：买走一张后商店列表会收缩，idx 立刻错位，
    连买第二张就会买错；而卡位的 x 这一回合内是固定的。
    """
    x = int(x)
    dev.tap(x, SHOP_CARD_Y)
    time.sleep(0.45)
    dev.tap(x, SHOP_CARD_Y)
    time.sleep(wait)
    return {"ok": True, "x": x}


def buy(dev, idx: int = 0, shot_dir="shots/buy"):
    """买第 idx 张卡（按当前列表序号）。连买多张请改用 buy_at(x)。"""
    live, shot = _shop_live(dev, shot_dir)
    if not live:
        return {"ok": False, "why": "no_cards", "shot": shot}
    if idx >= len(live):
        return {"ok": False, "why": "idx_out_of_range", "cards": live, "shot": shot}
    r = buy_at(dev, int(live[idx]))
    r.update({"idx": idx, "cards": live, "shot": shot})
    return r


buy_card = buy            # 旧名保留，指向同一实现


READY_XY = (1758, 165)           # 「准备就绪」按钮实测中心（calib 里的 1738,170 也在范围内）
READY_CONFIRM_XY = (1388, 725)   # 「确认」按钮：实测 x≈1388（1258 那一点落在取消与确认之间，等于没点）   # 「确认准备 / 剩余资金与指令」框的 ✔
READY_BTN_BOX = (1676, 128, 1842, 202)   # 按钮所在矩形，用来判「还停在休整期」


def _ready_btn_alive(png):
    """准备就绪按钮还在不在（在 = 仍是休整期）。

    不调 screens.detect：那是整帧多模板 NCC，一次几十秒。
    这里只数按钮矩形里的青绿色像素，纯 numpy，毫秒级。
    """
    from core import vision
    import numpy as np
    img = vision._load(png)
    x0, y0, x1, y1 = READY_BTN_BOX
    box = img[y0:y1, x0:x1].astype(np.int16)
    r, g, b = box[:, :, 0], box[:, :, 1], box[:, :, 2]
    teal = int(((g > 140) & (b > 110) & (r < 130)).sum())
    return teal > 800


def _tap_ext(dev, x, y):
    """用**独立进程**点一下。

    主循环里同一条 adb 通道上一直跑 screencap，紧接着注入的点击会被吞；
    单独起一个 python 进程点，实测必中（就绪按钮、确认按钮都一样）。
    """
    try:
        import subprocess, sys as _sys
        _r = subprocess.run([_sys.executable, "-m", "core.cli", "--serial", str(dev.serial),
                             "tap", str(int(x)), str(int(y))],
                            timeout=25, capture_output=True, text=True)
        return (_r.returncode == 0)
    except Exception as e:
        print(f"  [tap] 独立进程失败 {type(e).__name__}: {e}", flush=True)
        dev.tap(int(x), int(y))
        return False


def arrange(dev, rounds=10, cap=None):
    """照 bot.js::arrangeSteps 的做法：把整备区能上的人全部摆上棋盘，直到三种情况之一。

    bot.js 的 prep 顺序是 buyLoop → levelUp → spendDown → **arrangeSteps** → ready，
    也就是说「上人」永远是开战前的最后一步，而且是**循环到摆不下为止**，不是试一两次就算。

    终止条件（correspond bot.js chooseLineup 的 deployCap）：
      1) 整备区没人了；
      2) 场上没有可放的空格（`free_ground` 空 / 游戏报「剩余可放置角色：0」）；
      3) 场上人数到 `cap`（默认 DEPLOY_CAP=8，即 ps.deployCap）。
    返回 (placed, stopped_because)。
    """
    cap = int(cap or DEPLOY_CAP)
    placed = 0
    why = "ok"
    tried = set()        # 本次 arrange 已经尝试过的格子（无论成没成都不再选）
    plan_seq: list = []  # 由 brain.plan_layout 一次性排好的目标序列
    skip = 0
    for _ in range(rounds):
        png, units, _eq = stock(dev)
        if not units:
            why = "整备区空了"
            break
        try:
            from core import digits as _dg
            left = _dg.place_left_slide(png)
        except Exception:
            left = None
        # 注意：`place_left_slide` 的读数不可靠（数字在不同 x，偶尔读成 0），
        # **不能拿它当退出条件**，否则会立刻"摆满了"然后带着一手人开战。
        # 真正的退出条件只有「没格子」和「放不上」，它只写进 stop reason 供排查。
        if left == 0 and not free_ground(dev, png=png, occupied=list(_BOARD)):
            why = "剩余可放置角色=0 且没有空格"
            break
        if placed >= cap or len(_BOARD) >= cap:
            why = f"场上已到 {cap} 人"
            break
        # **必须把画面上已经站着人的格子也算进去**：place_at 不会写 _BOARD，
        # 只传 _BOARD 的话每轮都认为同一格是空的 → 一直往同一格放（用户看到的死循环）。
        try:
            _scr_occ = set(board_occupied(dev, png=png))
        except Exception:
            _scr_occ = set()
        _occ = set(_BOARD) | _scr_occ | set(tried)
        free = [c for c in free_ground(dev, png=png, occupied=list(_occ)) if c not in tried]
        if not free:
            why = "没有可放的空格"
            break
        # 目标格用 brain.plan_layout（照 bot.js planLayoutSteps 的骨架：先覆盖路线、再卡路）
        # 一次性排好整串，然后按序取——每轮重算会得到同一个"最优格"，是之前死循环的另一半原因。
        if not plan_seq:
            try:
                from core import brain as _br
                _pn = [{"name": (HAND_NAMES[i] if i < len(HAND_NAMES) else None)} for i in range(len(units))]
                plan_seq[:] = _br.plan_layout(_pn, free, round_no=int(_CUR_ROUND or 1))
            except Exception:
                plan_seq[:] = [tuple(c) for c in free]
        if not plan_seq:
            why = "布局没有可用目标"
            break
        k, j = plan_seq.pop(0)
        tried.add((int(k), int(j)))      # 关键：选中即拉黑，否则每轮都会挑到同一格死循环
        units = sorted(units, key=lambda u: u[0])
        sx, sy = int(units[0][0]), int(units[0][1])
        r = place_at(dev, sx, sy, int(k), int(j), grab_dy=0)
        if not r.get("on_tile"):
            # 拖拽被吞一次很常见，撤选后重试同一格
            try:
                dev.tap(*SELECT_CANCEL_XY)
                time.sleep(0.5)
            except Exception:
                pass
            r2 = place_at(dev, sx, sy, int(k), int(j), grab_dy=0)
            if not r2.get("on_tile"):
                # 这一格放不上就跳过它（可能被 boss/障碍占着、或干脆不可部署），
                # 继续试计划里的下一格——以前在这里 break，5 个人上完就停住了。
                tried.add((int(k), int(j)))
                skip += 1
                why = f"跳过（{k},{j}）"
                if skip >= 4:
                    why = f"连续放不上 4 格（最后 {k},{j}）"
                    break
                continue
        placed += 1
        skip = 0
    return placed, why


def battle_ready(dev, tries=4):
    """右上「准备就绪」+ 二次确认，并用**画面状态**确认真的进了战斗。

    教训（2026-12-10）：
      * 不能用「就绪按钮变暗」当判据——确认框会把整屏压暗，按钮区自然不亮，
        会被误判成「已进战斗」，于是回合永远不推进。判据改成 detect 出战斗态。
      * 不要在这里调 ensure_shop：`shop_state` 在手牌满时会误判，反复开合商店，
        点击全落在动画里被吞。
    """
    from core import screens as _sc, vision as _v
    # **准备就绪前必须先关掉详情面板**：点卡没买成（整备区已满/装备已满）会留下
    # 「干员/装备详情」面板，它是模态的——面板开着时点就绪完全无效，detect 还照样
    # 报 rest（因为面板不改主界面结构）。顶部的「休息一下」状态条点一下必关。
    try:
        dev.tap(*SELECT_CANCEL_XY)
        time.sleep(3.0)      # 留一段"输入静默期"：MuMu 的输入队列在被连续点击灌满后会丢事件
    except Exception:
        pass
    for i in range(max(1, tries)):
        # 连点三次：抓一次截图会短暂冻住 UI 线程，紧跟着的单次点击常被吞（实测手动点有效、
        # 程序点无效，就是这个原因）。就绪只会生效一次，多点几下无害。
        time.sleep(1.2)          # 上一张截图会把 UI 冻一下，先等它缓过来
        # **只点一次**：连点三次会让第二次点击落在「进场过渡」上，反而把这次就绪取消掉
        # （实测单点必进、连点必不进）。要重试交给外层 tries 循环 + 尾部轮询。
        # **用独立进程点这一下**：本进程一直在这个循环里跑 adb screencap，
        # 同一条 adb 通道上紧接着注入的点击常被吞；单独起一个 python 进程点，实测必中。
        try:
            import subprocess, sys as _sys
            _r = subprocess.run([_sys.executable, "-m", "core.cli", "--serial", str(dev.serial),
                                 "tap", str(READY_XY[0]), str(READY_XY[1])],
                                timeout=25, capture_output=True, text=True)
            print(f"  [ready] 独立进程点击 rc={_r.returncode} out={(_r.stdout or '').strip()[:60]} err={(_r.stderr or '').strip()[:80]}", flush=True)
            t = 0.0
        except Exception as _ext_e:
            print(f"  [ready] 独立进程点击失败：{type(_ext_e).__name__}: {_ext_e} → 退回 in-process tap", flush=True)
            t = dev.tap(*READY_XY)
        print(f"  [ready] tap at {READY_XY} ({t:.0f}ms)", flush=True)
        # **点完先别看画面**：这个模拟器上 screencap 会短暂冻住渲染线程，
        # 刚点完就截图会把「进场过渡」卡掉，看起来就像点击没生效。
        time.sleep(3.5)
        # **一律点一次确认**：这个「剩余资金与指令」框会被 detect 误判成 prep1/prep2，
        # 按名字判会漏点；而 (1388,725) 在没有框时落在棋盘空格上，无副作用。
        _nm = getattr(_sc.detect(_v._load(_snap(dev, "ready_dlg")))[0], "value", "?")
        if True:
            _tap_ext(dev, *READY_CONFIRM_XY)
            print(f"  [ready] 确认框（{_nm}）→ 点确认", flush=True)
            time.sleep(2.5)
        png = _snap(dev, "ready_check")
        name = getattr(_sc.detect(_v._load(png))[0], "value", "?")
        # 战斗 HUD（敌人进度 23/24 + 倒计时）在本项目的模板里认不出来，detect 会给 unknown；
        # 所以判据是「离开休整期」：rest → 任何别的画面都算进战斗。
        if name not in ("rest", "battle_rest") and not name.startswith("prep"):
            # prep1/prep2/prep3 = 选盟约/选策略/自选编队那三页，不是战斗
            return {"entered": True, "tries": i + 1, "screen": name}
        # 只有真的看到战斗态才算进战斗。unknown / dialog 都不算——
        # 之前把 unknown 当成功，导致「以为开打了」，回合永远不推进。
        if name in ("battle", "battle_fight", "fight", "in_battle"):
            return {"entered": True, "tries": i + 1, "screen": name}
        if name in ("unknown", "dialog", "popup"):
            dev.tap(*READY_CONFIRM_XY)   # 多半是确认框还没点掉
            time.sleep(1.2)
        # 还停在休整期：把这一下留成证据，便于事后判断是没点中还是框没点到
        try:
            import os, shutil
            os.makedirs("shots/ready_probe", exist_ok=True)
            shutil.copy(png, f"shots/ready_probe/try{i}_{name}.png")
        except Exception:
            pass
        print(f"  [ready] try{i} 仍是 {name}，再点一次", flush=True)
    # 点击生效有 1~3 秒延迟（进场动画 + 黑屏过渡），别在动画中间就判失败：
    # 之后再轮询最多 12 秒，只要离开休整期就认成功。
    # 一场战斗 20~30 秒，12 秒轮询会错过「刚打完回到休整期」，所以放宽到 ~45 秒。
    for _n in range(64):
        time.sleep(0.7)
        # 每 ~3 秒补点一次确认：这个框在某些回合会晚 1~2 秒才弹出来，
        # 只点一次就漏；没有框时这一下落在棋盘空格上，无副作用。
        if _n % 4 == 3:
            _tap_ext(dev, *READY_CONFIRM_XY)
        name = getattr(_sc.detect(_v._load(_snap(dev, "ready_poll")))[0], "value", "?")
        if name not in ("rest", "battle_rest"):
            print(f"  [ready] 延迟生效，画面已是 {name}", flush=True)
            return {"entered": True, "tries": tries, "screen": name}
    return {"entered": False, "tries": tries, "screen": "rest"}


def cancel_grab(dev):
    """放弃手上的拖拽（红「点击取消」）。

    拖拽失败时必须先调这个：牌会一直粘在手上（白菱形框 + 绿格高亮 + 右下
    「拖拽至此售出」），后续所有点击都会被当成"正在放牌"，验收会连锁失败。
    """
    xy = tap_key(dev, "screens.hf.grab_cancel", 1.0)
    return {"cancelled_at": xy, "screens": state(dev)[0].name}


def lobby2battle(dev, level: int = 1, strategy: int = 0):
    """一条龙：大厅 → 难度页 → 开局三步 → 战场。"""
    got = []
    got.append(enter_sim(dev, level=level))
    got.append(prep_ready(dev))
    got.append(pick_strategy(dev, idx=strategy))
    got.append(wait_battle(dev))
    return got


REFRESH_PT = (1813, 628)        # 商店「刷新」按钮
LEVEL_UP_PT = (583, 800)        # 「LEVEL 升级」按钮

# 掉线自救用的固定点（2026-12-09 实测，来自 MAA-PRTS patches.json 的坑位清单）
PT_AWAKE = (958, 767)           # 登录页「开始唤醒」
PT_TERMINAL = (1425, 242)       # 主页「终端」
PT_SIM_TODO = (1667, 367)       # 终端页右侧待办「卫戍协议 规程」
PT_RECONNECT = (1692, 947)      # 协议主界面右下「断线重连」
PT_ABANDON = (1267, 908)        # 协议主界面「放弃模拟」
PT_CONFIRM = (1450, 728)        # 放弃模拟的二次确认
PT_LOGIN_OK = (1280, 982)
PT_LEAVE_BASE_OK = (1258, 742)   # 「是否确认离开罗德岛基建？」的 ✔       # 「登录认证已失效」弹窗唯一 ✔


def recover_to_battle(dev, max_wait: float = 180.0) -> str:
    """把游戏救回对局。**幂等 + 只认已知画面**：判屏 → 走一步 → 重新判屏。

    只做三件事，别的画面一律不动手（盲点会点进助战页/基建页/开新局）：
      login  → 点「开始唤醒」
      main   → 点「终端」
      lobby  → 点「断线重连」
    返回最终停在哪个画面；一直卡在未知画面就返回 "stuck:<画面>" 交给人。
    """
    from core import screens, vision

    t0 = time.time()
    last = ""
    while time.time() - t0 < max_wait:
        png = _snap(dev, "recover")
        name = getattr(screens.detect(vision._load(png))[0], "value", "unknown")
        if name in ("rest", "battle_rest", "battle_fight", "prep_strategy"):
            return name
        if name == last:                     # 上一步没生效：别连点，交给人
            return "stuck:" + name
        last = name
        if name == "login":
            dev.tap(*PT_AWAKE)
            time.sleep(8)
            continue
        if name == "main":
            dev.tap(*PT_TERMINAL)
            time.sleep(3)
            continue
        if name == "lobby":
            dev.tap(*PT_RECONNECT)
            time.sleep(10)
            continue
        return "stuck:" + name               # diff / unknown / dialog …：不动手
    return "timeout"


DEPLOY_CAP = 8           # bot.js 的 ps.deployCap（沙盘可部署人数）
STATE_LEVEL = [1]
HAND_NAMES: list = []      # 手牌按购买顺序记的名字（整备区的人形没有名字文本，只能记账）        # 调度中心等级，升本成功后 +1（画面上的 LEVEL n 也可读，先记账）
UPGRADE_PRICE = {1: 4, 2: 8, 3: 12, 4: 16, 5: 20}


def read_round(png):
    """读顶部中间的「回合 N」。OCR 在小图上不稳，放到 3 倍再认，并做 1..20 的合理性过滤。"""
    try:
        from core import vision as _v
        img = _v._load(png)
        got = _v.ocr_region(img, (690, 20, 800, 75), scale=3)
        for it in got or []:
            t = str(it.get("text") or "").strip()
            if t.isdigit():
                n = int(t)
                if 1 <= n <= 20:
                    return n
    except Exception:
        pass
    return None


def battle_action(dev, png=None, limit_units: int = 2):
    """战斗期也要动手：把整备区还剩的干员补上场（费用够就往下放）。

    休整期结束前没来得及上场的人，战斗期仍可部署——完全不操作等于白送。
    只做「补人」这一件低风险事：技能点击容易误触面板，先不碰。
    返回 {"placed": [...], "why": ...}
    """
    out = {"placed": [], "why": None}
    png = png or _snap(dev, "battle")
    try:
        _p, units, _e = stock(dev, png=png)
    except Exception:
        units = []
    if not units:
        out["why"] = "整备区没人"
        return out
    try:
        free = free_ground(dev, png=png)
    except Exception:
        free = []
    if not free:
        out["why"] = "没有可用空位"
        return out
    # 战斗期补人要有优先级：先堵敌人来的方向（上两行），再往外铺。
    try:
        from core import layout as _ly
        free = sorted(free, key=lambda kj: _ly.score_cell(int(kj[0]), int(kj[1])), reverse=True)
    except Exception:
        pass
    for idx in range(min(limit_units, len(units), len(free))):
        sx, sy, _w, _h = sorted(units, key=lambda u: u[0])[0]
        k, j = free[idx]
        r = place_at(dev, int(sx), int(sy), int(k), int(j), grab_dy=0)
        _p2, _u2, _e2 = stock(dev)
        if len(_u2) >= len(units):
            out["why"] = f"没放上去（手牌 {len(units)}→{len(_u2)}）"
            break
        units = _u2
        out["placed"].append([k, j])
        if not units:
            break
    return out


def run_plan(dev, acts, dry: bool = False, shot_dir: str = "shots/run"):
    """把 policy.plan() 的动作表落成真实点击，返回逐步记录。

    支持 op：buy / refresh / ready / upgrade / sell / equip / place；
    其余 op 记 skip。这是唯一的对局执行入口。
    """
    from pathlib import Path
    Path(shot_dir).mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%H%M%S")
    done = []
    for i, a in enumerate(acts):
        op = a.get("op")
        rec = {"i": i, "op": op, "act": a, "ok": None}
        if dry:
            rec["ok"] = "dry"
            done.append(rec)
            continue
        try:
            if op == "buy":
                if globals().get("_EQUIP_FULL") and (a.get("kind") == "equip"):
                    rec["ok"] = "skip"
                    rec["why"] = "装备已满，这回合不再买装备"
                    done.append(rec)
                    continue
                # 买卡必须在商店展开态：上一趟为了落子把店收了，这里没开店就会点空。
                if ensure_shop(dev, "open") != "open":
                    rec["ok"] = False
                    rec["why"] = "shop_open_failed"
                    plan_ok = False
                    continue
                if a.get("x") is not None:
                    rec["ret"] = buy_at(dev, int(a["x"]))
                else:
                    rec["ret"] = buy_card(dev, idx=int(a["idx"]))
                if rec["ret"] and a.get("card"):
                    from core import policy as _p
                    _k, _rec = _p.classify_card(a["card"])
                    HAND_Q.append({"name": a["card"], "kind": _k})
            elif op == "refresh":
                dev.tap(*REFRESH_PT)
                time.sleep(1.4)
                rec["ret"] = {"xy": list(REFRESH_PT)}
            elif op == "upgrade":
                dev.tap(*LEVEL_UP_PT)
                time.sleep(1.2)
                STATE_LEVEL[0] = min(5, STATE_LEVEL[0] + 1)
                print(f"  [level] 升到 {STATE_LEVEL[0]} 级", flush=True)
                rec["ret"] = {"xy": list(LEVEL_UP_PT)}
            elif op == "ready":
                # 开战前只做一件事：把商店收起来。
                # **不要调 ensure_hand_visible**：它在手牌区判定失败时会连点三次开合键，
                # 商店来回滑动，紧接着的就绪点击全落在动画里被吞（实测手动点必进、程序点不进）。
                # **这一趟不碰商店**：实测「收店」这一步会让 MuMu 的输入线程缓一下，
                # 紧接着的就绪点击被吞（同一条序列单独跑必成功）。买卡那趟已经收过店了。
                # 硬门禁：整备区还有人就不许点准备就绪（空手进战斗会白掉生命）。
                _png_r, _u_r, _e_r = stock(dev)
                # 场上一个空格都没有时，整备区剩下的人本来就没地方放（游戏也会在开战时销毁），
                # 这时候再拦就永远等不到战斗了。
                # **开战判据用游戏自己的计数**：右上「剩余可放置角色：N」。
                # N>0 说明这回合还能上人，先别开战；N==0 就是"摆到最满了"，立刻开。
                try:
                    from core import digits as _dg
                    _left = _dg.place_left_slide(_png_r)
                except Exception:
                    _left = None
                if _left is not None and _left == 0:
                    _u_r = []          # 位子满了，整备区剩下的人开战时会销毁，直接放行
                _free_r = free_ground(dev, png=_png_r, occupied=st.get("board") or [])
                # 「摆到最满就开战」：一次落空可能只是拖拽被吞，连着两次落空就认定
                # 这回合没位子了（游戏会显示「剩余可放置角色：0」），立刻放行。
                # 完整开战条件（用户给定）：
                #   (剩余可放置==0 or 整备区人==0) and 阵容分已是最优
                # 前两项由下面判定；「最优」= 没有「买得起且比场上最弱更强」的卡了。
                _full = (_left == 0)          # 游戏说剩余可放置 0 → 摆满了
                _can_place = (not _full) and bool(_free_r)
                _have_hand = bool(_u_r)
                _improv = _pending_upgrade(st, money)
                # **不能加「有更值得买的卡」这个条件**：那等于「没卡可买就带着一手人开战」。
                # 场上有空位 + 整备区有人 = 必然还要上人（上人是白赚的战力，游戏也允许重复放）。
                # 唯一例外：游戏自己说「剩余可放置角色：0」（_left==0），那才是真摆满了。
                _BLOCKED = _have_hand and _can_place and _left != 0 and _NO_PLACE_PASSES < 3
                if _BLOCKED:
                    globals()["_READY_BLOCKS"] = globals().get("_READY_BLOCKS", 0) + 1
                    rec["ok"] = False
                    rec["why"] = (f"整备区还有 {len(_u_r)} 个干员、还能放，"
                                  f"且 {_improv} 比场上最弱格更强")
                    print(f"  [ready] 门禁拦下（第 {globals()['_READY_BLOCKS']} 次）：{rec['why']}", flush=True)
                    done.append(rec)
                    continue
                print(f"  [ready] left={_left} hand={len(_u_r)} free={len(_free_r)} "
                      f"improv={( _improv or {}).get('name') if isinstance(_improv, dict) else _improv}", flush=True)
                _ret = battle_ready(dev)
                rec["ret"] = _ret
                rec["ok"] = bool(_ret.get("entered"))
                if not rec["ok"]:
                    rec["why"] = "点了准备就绪但没进战斗（按钮可能被动画吞）"
            elif op in ("sell", "equip"):
                from core import battle as bt
                fn = {"sell": bt.sell, "equip": bt.equip}[op]
                kw = dict(layer=a.get("layer", "ground"))
                rec["ret"] = fn(dev, int(a["k"]), int(a["j"]), **kw)
            elif op == "place":
                # 落子前必须收店（手牌会下移到 y≈910 才拖得动），再当场扫一次手牌取实际质心
                ensure_shop(dev, "closed")
                # 只有详情面板真的开着才撤选。原来这里是"每趟都点一下顶部状态条"，
                # 结果把点击消耗在无用位置，还会打断即将生效的准备就绪。
                try:
                    _pk = _snap(dev, "panel_chk")
                    if detail_panel_open(_pk):
                        dev.tap(*SELECT_CANCEL_XY)
                        time.sleep(0.5)
                except Exception:
                    pass
                _png, units, _eq = stock(dev)
                units = sorted(units, key=lambda u: u[0])
                if not units:
                    rec["ok"] = "skip"
                    rec["why"] = "整备区没有可上场的干员"
                    done.append(rec)
                    continue
                # 手牌里干员和装备在像素上不容易分，靠 stock() 按块高切：
                # 干员立绘高（h≈181），装备牌矮。stock 已经把两者分开了，这里直接用 units。
                # （2026-12-09：xrange 放宽到 (700,1620) 之后，3 干员 + 3 装备能正确切出来；
                #   之前 x 起点 1040 会把最左边两张牌整个漏掉。）
                qi = None
                for i, it in enumerate(HAND_Q):
                    if i < len(units) and it.get("kind") == "unit":
                        qi = i
                        break
                if qi is None:
                    qi = 0                 # 账对不上就用最左那个干员，先上场再补账
                sx, sy, _w, _h = units[qi]
                # 抓取点：stock() 交出来的 cy 已经是身体中心（槽位法=固定 860 行，
                # 兜底法已从质心减去 0.42h），所以这里直接按 cy 抓，不再二次偏移。
                gy = int(sy)
                _n0 = len(units)
                r = place_at(dev, int(sx), gy, int(a["k"]), int(a["j"]), grab_dy=0)
                # 真判据：手牌少一张才算放上去（_landed 会被画面噪点骗，实测空手也报 ok）
                _png2, _u2, _e2 = stock(dev)
                if len(_u2) < _n0 and HAND_NAMES:
                    HAND_NAMES.pop(0)
                if len(_u2) >= _n0:
                    r["on_tile"] = False
                    r["why"] = f"手牌没减少（{_n0}→{len(_u2)}），没放上去"
                if not r["on_tile"]:
                    # 第一次没上：很可能是上一次操作把「干员详情」面板留在了屏幕上
                    # （拖拽被识别成点击就会弹面板，面板一开整轮全卡）。撤选后重来一次。
                    try:
                        dev.tap(*SELECT_CANCEL_XY)
                        time.sleep(0.6)
                    except Exception:
                        pass
                    ensure_shop(dev, "closed")
                    _p2, u2, _e2 = stock(dev)
                    u2 = sorted(u2, key=lambda u: u[0])
                    if u2:
                        sx2, sy2 = int(u2[-1][0]), int(u2[-1][1])
                        r = place_at(dev, sx2, sy2, int(a["k"]), int(a["j"]), grab_dy=0)
                rec["ret"] = r
                if not r["on_tile"]:
                    # 落空就把它记成占位：多半是这一格其实有人/这回合不允许再放。
                    # 这样 free 会收敛到 0，随后放行「准备就绪」，不会无限 place。
                    try:
                        _BOARD.add((int(a["k"]), int(a["j"])))
                        globals()["_PLACE_FAIL_STREAK"] = _PLACE_FAIL_STREAK + 1
                    except Exception:
                        pass
                    # 拉黑要谨慎：一次落空可能只是拖拽被吞，连着拉黑会把整张图拉空
                    # （实测把 13 个可站格拉黑了 11 个 → free 归零 → 手牌永远放不下去）。
                    _key = (int(a["k"]), int(a["j"]))
                    _FAIL_TRIES[_key] = _FAIL_TRIES.get(_key, 0) + 1
                    if _FAIL_TRIES[_key] >= 3:
                        mark_bad_tile(*_key)
                        rec["why"] = "这一格连续 3 次落空，拉黑"
                    else:
                        rec["why"] = f"这一格没放上去（第 {_FAIL_TRIES[_key]} 次），先不拉黑"
                    rec["ok"] = "skip"
                    done.append(rec)
                    # 这里**不能 break**：一 break 后面的 ready 永远轮不到，
                    # 而这一回合往往已经「剩余可放置角色：0」，放不上去就是因为没位子了。
                    continue
                try:
                    _BOARD.add((int(a["k"]), int(a["j"])))
                except Exception:
                    pass
                globals()["_PLACE_FAIL_STREAK"] = 0
                _placed = HAND_Q.pop(qi)
                if _placed.get("name"):
                    DEPLOYED.append(_placed["name"])
            else:
                rec["ok"] = "skip"
                done.append(rec)
                continue
            rec["ok"] = True
        except Exception as e:
            rec["ok"] = False
            rec["err"] = f"{type(e).__name__}: {e}"
        done.append(rec)
        dev.capture_png(f"{shot_dir}/run-{stamp}-{i}-{op}.png")
    return {"acts": done, "n": len(done),
            "fails": [r for r in done if r["ok"] is False]}


def autoplay(dev, max_rounds: int = 15, dry: bool = False, round0: int = 1,
             money0: int | None = None, poll: float = 2.0, passes: int = 4):
    """整局自动：每个休整期分几趟「读→决策→执行」，直到超轮数或失败。

    一个休整期必须分两趟走，因为商店开合会改变可见内容：
      趟 1（商店展开）：只买卡（buy/refresh/upgrade），执行完自动收店；
      趟 2（商店收起）：手牌可见，plan 才会排出 place，把整备区的干员放上场；
      后续趟：没事可做就只剩 ready，这时才准备就绪、进下一回合。

    回合数与资金都由这里记账，不依赖 OCR（模板还不全）：
    - 回合：进局置 round0，每次准备就绪成功 +1
    - 资金：回合开始 = policy.income_of(round)（实测 round1=4，吻合），按实际成交扣减
    OCR 读得出时以 OCR 为准；两者都在就顺手把当前帧数位存成模板（自监督补模板）。
    """
    from core import digits, policy, screens, vision
    try:
        import faulthandler
        faulthandler.dump_traceback_later(40, repeat=True)
    except Exception:
        pass
    hist = []
    rnd = int(round0)
    saw_battle = False                    # 见过战斗期才允许 rnd+1，防止记账虚涨
    last_bench = 0                        # 上一趟读到的手牌数，用来决定下一趟开店还是收店
    money = money0 if money0 is not None else policy.income_of(rnd)
    tried = 0
    while rnd <= max_rounds and tried < max_rounds * passes * 3:
        tried += 1
        png = f"shots/auto-{time.strftime('%H%M%S')}.png"
        dev.capture_png(png)
        img = vision._load(png)
        scr = getattr(screens.detect(img)[0], "value", "")
        if scr in ("unknown", "popup", "dialog"):
            # 只认「道具补给 / 战术决策」这种三选一：标题在左上，OCR 一次确认后再点，
            # 绝不盲点（盲点实测会跑进助战页/基建页）。
            try:
                from core import vision as _v
                _it = _v.ocr_region(img, (140, 20, 1100, 150), scale=3.0) or []
                title = "".join(str(x.get("text", "")) for x in _it)
            except Exception:
                title = ""
            if any(k in title for k in ("道具补给", "战术决策")):
                dev.tap(458, 550)          # 选左边那张
                time.sleep(1.5)
                dev.tap(500, 730)          # 确认选择
                time.sleep(2.0)
                hist.append({"round": rnd, "pick": "免费补给/战术决策", "title": title.strip()[:12]})
                continue
            miss = globals().get("_RECOVER_MISS", 0) + 1
            globals()["_RECOVER_MISS"] = miss
            if miss >= 45:
                globals()["_RECOVER_MISS"] = 0
                where = recover_to_battle(dev)
                hist.append({"recover": where})
                if where == "timeout":
                    break
            time.sleep(poll)
            continue
        if scr not in ("rest", "battle_rest"):
            # 战斗期不再干睡：把整备区剩下的人补上场（费用够就放），优先堵上两行。
            # 只要离开了休整期，就说明这次「准备就绪」真的把战斗打起来了
            # （战斗期在 detect 里的名字不稳定，按「不是 rest」判更稳）。
            saw_battle = True
            try:
                ba = battle_action(dev, png=png)
            except Exception as _e:
                ba = {"err": f"{type(_e).__name__}: {_e}"}
            print(f"  [battle] placed={len(ba.get('placed') or [])} why={ba.get('why')}", flush=True)
            if ba.get("placed"):
                hist.append({"round": rnd, "battle": ba})
            globals()["_RECOVER_MISS"] = 0
            time.sleep(poll)
            continue
            # 结算/加载/选策略：都不该动手，只等。等太久才自救。
            miss = globals().get("_RECOVER_MISS", 0) + 1
            globals()["_RECOVER_MISS"] = miss
            if miss >= 45:
                globals()["_RECOVER_MISS"] = 0
                where = recover_to_battle(dev)
                hist.append({"recover": where})
                if where == "timeout":
                    break
            time.sleep(poll)
            continue
        # 一趟开店买卡、一趟收店看手牌：商店开合决定「能看见什么」，
        # 一直收着店 store 恒空 → plan 永远不买；一直开着店 bench 恒空 → 永远不落子。
        # 店开着就读不到手牌，读不到手牌就没法落子；所以只要手上还有人，
        # 这一趟必须收店去放人——否则会「一直买、一直不放」，最后空着手上场。
        _want_open = (last_bench == 0) and money >= 1
        try:
            ensure_shop(dev, "open" if _want_open else "closed")
        except Exception:
            pass
        st = read_state(dev, round_no=rnd, cards=True, money=money)
        try:
            last_bench = len(st.get("bench") or [])
        except Exception:
            last_bench = 0
        # OCR 资金只有 3/4/6 三个模板，读出来经常错（会把 6 读成 1），
        # 所以默认不信 OCR：以记账为准，仅当它和记账一致时才顺手补模板。
        _ocr = st.get("money")
        # 装备满了还去点卡，游戏不会扣钱，但我们的账会扣 → 记账和现实脱节。
        _full_equip = equip_full_toast(png)
        if _full_equip:
            # 装备满了就本局不再买装备：否则会一直点那张买不进来的 1 费装备卡，
            # _improv 永远不为 None → 开战门禁永远拦着 → 回合推不动。
            globals()["_NO_EQUIP"] = True
            globals()["_NO_BUY"] = True     # 「整备区已达上限」也是同一种橙色提示：本回合别再买
        st["money"] = money
        if _ocr is not None:
            if int(_ocr) == int(money):
                try:
                    digits.learn(img, "money", int(_ocr))
                except Exception:
                    pass
        if st.get("shop") is None:          # 不在休整期（战斗中/结算/掉线）
            miss = globals().get("_RECOVER_MISS", 0) + 1
            globals()["_RECOVER_MISS"] = miss
            if miss >= 3:                    # 连续三次都读不到休整期 → 自救
                globals()["_RECOVER_MISS"] = 0
                where = recover_to_battle(dev)
                hist.append({"recover": where})
                if where == "timeout":
                    break
            time.sleep(poll)
            continue
        globals()["_RECOVER_MISS"] = 0
        acts = policy.plan(st)
        # 手牌以「格心有人」为准（read_state 的历史实现偶尔空手），并把结果回填给 plan。
        try:
            _png2, _u, _e = (stock(dev, png=st.get("png")) if st.get("shop") == "closed"
                             else (None, [], []))
            if _u:
                st["bench"] = _u
            # 进度表与画面对不上时，每回合只认一次（认一张 ~1.4 秒，别每趟都认）
            # 认牌要 OCR（每张 ~1.4 秒 + 详情页再 OCR），手上一堆人时一趟能跑掉好几分钟，
            # 而且 HAND_Q 会因为落子/失败长期对不上，条件一直为真 → 每趟都全量认一遍。
            # 现在：每回合最多一次，且整备区 >6 人时直接跳过（那种时候账本对齐没什么价值）。
            if globals().get("_SYNCED_ROUND") != rnd and 0 < len(_u) <= 6:
                globals()["_SYNCED_ROUND"] = rnd
                try:
                    hand_sync(dev, learn=True)
                except Exception as _e2:
                    print("  [warn] hand_sync:", _e2)
        except Exception as _e:
            print("  [warn] stock/sync:", _e)
        # 兜底：政策层偶尔不排 place（它在等 deployed 账），手上有牌、场上有空位就直接补。
        _bench_n = len(st.get("bench") or [])
        _free = st.get("free") or []
        if _bench_n and _free and not any(a["op"] == "place" for a in acts):
            for _i in range(min(_bench_n, len(_free))):
                _k, _j = _free[_i]
                acts.insert(0, {"op": "place", "why": "手上还有牌、有空位，补上场", "k": _k, "j": _j})
        # 政策层只给了 ready 时，先确认「手上是不是真的没人」：
        # 店开着的时候 bench 恒读成 0，会一路 ready 到把干员销毁。
        if any(a["op"] == "ready" for a in acts) and not any(a["op"] == "place" for a in acts):
            ensure_hand_visible(dev)
            _png_f, _u_f, _e_f = stock(dev)
            if _u_f:
                from core import layout as _lay
                _free_f = free_ground(dev, png=_png_f, occupied=st.get("board") or [])
                _tg = _lay.plan_placement(len(_u_f), ground=_free_f)
                _pre = [{"op": "place", "k": k, "j": j,
                         "why": f"手上还有 {len(_u_f)} 人，先上场再说话"} for k, j in _tg]
                acts = _pre + [a for a in acts if a["op"] != "ready"] + \
                       [a for a in acts if a["op"] == "ready"]
        try:
            _left2 = __import__("core.digits", fromlist=["x"]).place_left_slide(st.get("png"))
        except Exception:
            _left2 = None
        if _left2 == 0:
            acts = [a for a in acts if a.get("op") != "place"]
        try:
            globals()["_EQUIP_FULL"] = equip_full_toast(_snap(dev, "equipfull"))
        except Exception:
            pass
        if len(st.get("bench") or []) >= 8:
            globals()["_NO_BUY"] = True      # 整备区快塞满了，再买只会一直弹「已达上限」
        # 用画面上的「回合 N」校正账本：回合靠计时器自然推进时，本地 rnd 不会动。
        try:
            _r_pic = read_round(png)
            if _r_pic and _r_pic != rnd:
                print(f"  [round] 画面回合 {_r_pic}，账本 {rnd} → 以画面为准", flush=True)
                rnd = _r_pic
                globals()["_NO_BUY"] = False
                globals()["_NO_EQUIP"] = False
                globals()["_BUY_TRIES"] = 0
        except Exception:
            pass
        globals()["_CUR_ROUND"] = rnd      # 让 ground_pool 知道这回合是不是 boss 场
        # 新回合开始商店是收着的，不打开就永远读不到货、也就不买卡。
        if globals().get("_SHOP_ROUND") != rnd:
            globals()["_SHOP_ROUND"] = rnd
            try:
                ensure_shop(dev, "open")
            except Exception as _e3:
                print(f"  [shop] 打开失败 {_e3}", flush=True)
        try:
            from core import layout as _ly2
            _pool = ground_pool(rnd)
            if rnd >= 14 and _pool:
                _ly2.BOSS_SIDE_J = max(j for _k, j in _pool) - 0   # boss 从最外一侧来
            else:
                _ly2.BOSS_SIDE_J = None
        except Exception:
            pass
        # 本回合买卡次数上限：整备区满时游戏会一直拒，点多了还会把倒计时拖住。
        if any(a.get("op") == "buy" for a in acts):
            globals()["_BUY_TRIES"] = globals().get("_BUY_TRIES", 0) + 1
            if globals()["_BUY_TRIES"] > 6:
                globals()["_NO_BUY"] = True
        if globals().get("_NO_BUY"):
            acts = [a for a in acts if a.get("op") != "buy"]   # 整备区满了就别再点卡
        ops = [a.get("op") for a in acts]
        actionable = [a for a in acts if a["op"] in
                      ("buy", "refresh", "upgrade", "place", "sell", "equip", "swap")]
        if not actionable:
            # **直接调 battle_ready**，不要绕 run_plan：绕一层之后 ready 的实际执行点
            # 和这里看到的日志对不上（明明打印了「准备就绪」却没有任何 [ready] 输出），
            # 排查成本远高于这一层间接调用带来的价值。
            if any(a["op"] == "ready" for a in acts) and not dry:
                # 开战前最后一步固定是 arrange（bot.js 的 prep 顺序：买完 → 升本 → 花光 → 上人 → ready）
                _ap, _aw = arrange(dev)
                if _ap:
                    print(f"  [arrange] 上场 {_ap} 人，停因：{_aw}", flush=True)
                _rr = battle_ready(dev)
                print(f"  [ready] 直调返回 {_rr}", flush=True)
                if _rr.get("entered"):
                    saw_battle = True
            else:
                run_plan(dev, [a for a in acts if a["op"] == "ready"], dry=dry,
                         shot_dir="shots/auto")
            hist.append({"round": rnd, "money": money, "ops": ops})
            if saw_battle:
                print(f"[round {rnd}] money={money} ops={ops} -> 准备就绪，进第 {rnd + 1} 回合")
                rnd += 1
                globals()["_NO_BUY"] = False
                globals()["_NO_EQUIP"] = False
                money = policy.income_of(rnd)
                saw_battle = False
            else:
                # 没见过战斗就说明这一下没真进去，别急着加回合号
                print(f"[round {rnd}] money={money} ops={ops} -> 准备就绪（未见战斗，回合号不动）")
            # 别在这里轮询 state()：它对整帧做多模板 NCC，一次能跑几十秒，
            # 看上去就是「卡死」。睡够切换时间直接回到主循环，主循环自己会 read_state。
            time.sleep(9)
            continue
        _bench_before = len(st.get("bench") or [])
        rec = run_plan(dev, actionable, dry=dry, shot_dir="shots/auto")
        # 买卡是不是真买进来了：手牌张数没变就说明这一下被拒了（整备区已满/装备已满），
        # 本回合不要再买——否则每趟都点同一张卡，钱不扣卡不消失，账本还照扣。
        if "buy" in ops and not dry:
            try:
                _b_after = len(stock(dev)[1])
                if _b_after <= _bench_before:
                    globals()["_NO_BUY"] = True
                    print(f"  [buy] 手牌没变（{_bench_before}→{_b_after}），本回合停止买卡", flush=True)
            except Exception:
                pass
        for r in rec["acts"]:
            if r.get("ok") is not True:
                continue
            a = r["act"]
            if r["op"] == "buy":
                try:
                    if a.get("card"):
                        HAND_NAMES.append(str(a["card"]))
                except Exception:
                    pass
                if not _full_equip:
                    money -= int(a.get("cost") or 0)
            elif r["op"] == "refresh":
                money -= 1
            elif r["op"] == "upgrade":
                if not _full_equip:
                    money -= int(a.get("cost") or 4)
        # 不清 _NO_BUY：toast 会淡出，下一趟采样可能是 False → 又会去点卡。
        # 只在「回合真的推进」时清（见 saw_battle 分支）。
        hist.append({"round": rnd, "money": money, "ops": ops,
                     "fails": [f["op"] for f in rec["fails"]]})
        _okplace = sum(1 for d in rec.get("acts", []) if d.get("op") == "place" and d.get("ok") is True)
        globals()["_NO_PLACE_PASSES"] = 0 if _okplace else _NO_PLACE_PASSES + 1
        print(f"[round {rnd}] money={money} ops={ops} fails={len(rec['fails'])} "
              f"placed={_okplace} nop={_NO_PLACE_PASSES}")
        if any(a["op"] == "buy" for a in actionable):
            ensure_shop(dev, "closed")
    return {"rounds": rnd - 1, "hist": hist}


# ---------------- CLI ----------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser("core.flows")
    ap.add_argument("--serial", default="127.0.0.1:16384")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("state")
    p = sub.add_parser("enter-sim")
    p.add_argument("--level", type=int, default=1)
    p = sub.add_parser("prep")
    p.add_argument("--strategy", type=int, default=0)
    p = sub.add_parser("wait-battle")
    p = sub.add_parser("shop")
    p.add_argument("--want", choices=["open", "closed"], default="closed")
    p = sub.add_parser("buy")
    p.add_argument("--idx", type=int, default=0)
    p = sub.add_parser("ready")
    p = sub.add_parser("cancel")
    p = sub.add_parser("lobby2battle")
    p.add_argument("--level", type=int, default=1)
    p.add_argument("--strategy", type=int, default=0)
    p = sub.add_parser("plan")
    p.add_argument("--png", default=None)
    p = sub.add_parser("run")
    p.add_argument("--dry", action="store_true")
    p = sub.add_parser("auto")
    p.add_argument("--dry", action="store_true")
    p.add_argument("--rounds", type=int, default=15)
    p.add_argument("--round0", type=int, default=1, help="从第几回合开始记账")
    p.add_argument("--money0", type=int, default=None, help="起始资金（不给就按收入表推）")

    args = ap.parse_args(argv)
    from core.device import Device
    dev = Device(serial=args.serial)

    if args.cmd == "state":
        print(state(dev))
    elif args.cmd == "enter-sim":
        print(enter_sim(dev, level=args.level))
    elif args.cmd == "prep":
        print(prep_ready(dev), pick_strategy(dev, idx=args.strategy))
    elif args.cmd == "wait-battle":
        print(wait_battle(dev))
    elif args.cmd == "shop":
        print(ensure_shop(dev, want=args.want))
    elif args.cmd == "buy":
        print(buy_card(dev, idx=args.idx))
    elif args.cmd == "ready":
        print(battle_ready(dev))
    elif args.cmd == "cancel":
        print(cancel_grab(dev))
    elif args.cmd == "lobby2battle":
        for step in lobby2battle(dev, level=args.level, strategy=args.strategy):
            print(step)
    elif args.cmd == "plan":
        import json as _json
        st = read_state(dev)
        acts = policy.plan(st)
        print(_json.dumps({"state": st, "acts": acts,
                           "summary": policy.summarize(acts)},
                          ensure_ascii=False, indent=2, default=str))
    elif args.cmd == "run":
        import json as _json
        st = read_state(dev)
        acts = policy.plan(st)
        print(_json.dumps({"state": st, "acts": acts}, ensure_ascii=False, default=str))
        print(run_plan(dev, acts, dry=args.dry))
    elif args.cmd == "auto":
        print(autoplay(dev, max_rounds=args.rounds, dry=args.dry,
                       round0=args.round0, money0=args.money0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
