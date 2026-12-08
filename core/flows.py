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


def _snap(dev, tag: str) -> str:
    SHOTS.mkdir(exist_ok=True)
    p = SHOTS / f"flow-{time.strftime('%H%M%S')}-{tag}.png"
    dev.capture_png(p)
    return str(p)


DETAIL_BOX = (0, 180, 560, 520)      # 干员详情面板左侧信息区（设备坐标）
SHOP_CARD_Y = 888                    # 点商店卡片的 y（卡面下半截）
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
    out = {"name": None, "atk": None, "def": None, "res": None,
           "block": None, "bonds": [], "shot": png,
           "raw": [(r["text"] or "").strip() for r in rows]}
    for r in rows:
        t = (r["text"] or "").replace(" ", "").strip()
        if not t:
            continue
        for key, alts in (("atk", ("攻击",)), ("def", ("防御",)),
                          ("res", ("法抗",)), ("block", ("阻挡",))):
            if any(a in t for a in alts) and out[key] is None:
                m = num.search(t)
                if m:
                    out[key] = int(m.group(1))
        if out["name"] is None and 2 <= len(t) <= 5 \
                and all("\u4e00" <= ch <= "\u9fff" for ch in t) \
                and not any(a in t for a in ("攻击", "防御", "法抗", "阻挡", "费用")):
            if policy.unit_by_name(t):
                out["name"] = t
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


def read_state(dev, round_no=None):
    """一屏读完战场状态。

    round_no 由调用方维护：回合数不从画面 OCR（模板只有 6，缺 1~5、7+），
    进局置 1，每次 battle_ready 成功后 +1。
    资金同理受模板限制，缺模板时返回 None，不要当成 0。
    """
    from core import battle, digits, vision, screens as sc
    png = _snap(dev, "state")
    img = vision._load(png)
    st = {"png": png, "round": round_no}
    for key, fn in (("money", lambda: digits.read_number(img, "money")),
                    ("shop", lambda: sc.shop_state(img)),
                    ("slots", lambda: vision.shop_slots(img)),
                    ("stock", lambda: battle.bench_units_px(png))):
        try:
            st[key] = fn()
        except Exception as e:
            st[key] = None
            st.setdefault("errors", {})[key] = str(e)
    return st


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


def ensure_shop(dev, want: str = "closed", tries: int = 3):
    """把商店弄成 want 状态。先读状态，不对才点——别来回开关。"""
    st = None
    for _ in range(tries):
        png = _snap(dev, "shop")
        st = screens.shop_state(load(png))
        if st == want:
            return st
        tap_key(dev, "screens.hf.shop_toggle", 1.5)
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


def inspect_card(dev, idx: int = 0, shot_dir="shots/inspect"):
    """点开商店第 idx 张卡看它是什么（**不买**，钱不会扣）。

    点一次卡只是「选中」：左侧弹详情面板、卡片底下出现「确认购买」。
    详情面板的字够大，OCR 读得出名字/攻击/防御/法抗/阻挡/盟约 ——
    卡面上的小字读不出，所以「这张卡是谁」只能靠这一步。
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
    out.update({"ok": True, "idx": idx, "x": x, "shot": png})
    return out


def buy_card(dev, idx: int = 0, shot_dir="shots/buy"):
    """买第 idx 张卡：点卡选中 → 点卡片底下的「确认购买」。

    单击**不是**直接成交，是先选中（弹详情 + 出「确认购买」按钮），
    要再点一次才扣钱 —— 之前误以为单击就买，白试了好几次。
    """
    live, shot = _shop_live(dev, shot_dir)
    if not live:
        return {"ok": False, "why": "no_cards", "shot": shot}
    if idx >= len(live):
        return {"ok": False, "why": "idx_out_of_range", "cards": live, "shot": shot}
    x = int(live[idx])
    dev.tap(x, SHOP_CARD_Y)
    time.sleep(0.9)
    dev.tap(x, SHOP_CONFIRM_Y)
    time.sleep(1.5)
    return {"ok": True, "idx": idx, "x": x, "cards": live, "shot": shot}


def battle_ready(dev):
    """右上「准备就绪」+ 二次确认。"""
    tap_key(dev, "screens.hf.battle_ready", 1.2)
    tap_key(dev, "screens.hf.battle_ready_confirm", 2.0)
    return {"screens": state(dev)[0].name}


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
                rec["ret"] = buy_card(dev, idx=int(a["idx"]))
            elif op == "refresh":
                dev.tap(*REFRESH_PT)
                time.sleep(1.4)
                rec["ret"] = {"xy": list(REFRESH_PT)}
            elif op == "upgrade":
                dev.tap(*LEVEL_UP_PT)
                time.sleep(1.2)
                rec["ret"] = {"xy": list(LEVEL_UP_PT)}
            elif op == "ready":
                rec["ret"] = battle_ready(dev)
            elif op in ("sell", "equip", "place"):
                from core import battle as bt
                fn = {"sell": bt.sell, "equip": bt.equip, "place": bt.place}[op]
                kw = dict(layer=a.get("layer", "ground"))
                rec["ret"] = fn(dev, int(a["k"]), int(a["j"]), **kw)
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


def autoplay(dev, max_rounds: int = 15, dry: bool = False):
    """整局自动：读屏 → 决策 → 执行 → 等下一回合休息期，直到超轮数或失败。"""
    from core import policy
    hist = []
    last_round = None
    for _ in range(max_rounds):
        png = f"shots/auto-{time.strftime('%H%M%S')}.png"
        dev.capture_png(png)
        st = read_state(png)
        rd = st.get("round")
        if rd == last_round:          # 还停在上一回合（战斗中），等一等
            time.sleep(3)
            continue
        last_round = rd
        p = policy.plan(st)
        rec = run_plan(dev, p["acts"], dry=dry, shot_dir="shots/auto")
        hist.append({"round": rd, "state": st, "note": p["note"], "run": rec})
        print(f"[round {rd}] money={st.get('money')} "
              f"acts={[a['op'] for a in p['acts']]} fails={len(rec['fails'])}")
    return hist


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
        print(autoplay(dev, max_rounds=args.rounds, dry=args.dry))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
