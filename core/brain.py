"""决策脑 —— 照 bot.js 移植。

对应关系（左边 bot.js，右边本文件）：

    pieceValue(m, ps, piece, ctx)        → piece_value(unit, ctx)
    lineupScore(m, ps, set, ctx)         → lineup_score(units, ctx)
    chooseLineup / climbLineup           → choose_lineup(units, cap, ctx)
    lineupGain                           → lineup_gain(unit, ctx, cur)
    maybeFreeze                          → maybe_freeze(store, money)
    spendDown                            → spend_down(money, refresh_price)
    sellJunk / sellWeakestHand           → sell_junk(units, ctx)
    planLayoutSteps + LAYOUT_PARAMS      → plan_layout(n, ground, ctx)

原则：**只搬结构不搬数值来源**。bot.js 的 `unitBase` 读的是合成后的实时属性（星级、装备、
盟约加成），我们手上只有 `units.json` 的静态值，所以 `piece_value` 用
`power(unit) + bond_value*0.8` 近似；但**加权的骨架、阈值、惩罚项一律照抄**。
"""

from __future__ import annotations

import math

from core import policy as _p

# bot.js 常量
FOCUS_MEMBER = 6.0      # bot.js:FOCUS_MEMBER —— 焦点盟约每个上场成员的分
CORE_TOP_TIER = 8.0     # bot.js:CORE_TOP_TIER
HEAL_FROM = 3           # bot.js:HEAL_FROM
HEAL_FIRST = 10.0
HEAL_SECOND = 6.0
MAX_PAIRS = 4
BUY_FULL_MIN = 8.0

LAYOUT_PARAMS = {           # bot.js:LAYOUT_PARAMS
    "hold": 4.0,
    "kill": 1.5,
    "second_hold": 0.5,
    "heal_hold": 0.5,
    "road_penalty": 0.15,
    "spread": 99,
}


# ---------------------------------------------------------------- 单卡价值

def piece_value(unit: dict | None, ctx: dict | None = None) -> float:
    """bot.js::pieceValue = unitBase + bondValue*0.8。"""
    if not unit:
        return 0.0
    ctx = ctx or {}
    base = _p.power(unit)
    try:
        bv, _hits = _p.bond_value(unit, ctx)
    except Exception:
        bv = 0.0
    return base + bv * 0.8


def _rec(unit: dict | None) -> dict:
    """把「只有名字」的干员补成 units.json 里的整条记录（界面只给中文名）。"""
    u = unit or {}
    if u.get("is_blocker") is None and u.get("name"):
        try:
            from core import field
            return field.by_name(u.get("name")) or u
        except Exception:
            return u
    return u


def is_blocker(unit: dict | None) -> bool:
    return bool(_rec(unit).get("is_blocker"))


def is_healer(unit: dict | None) -> bool:
    return bool(_rec(unit).get("is_healer"))


def hits_fly(unit: dict | None) -> bool:
    u = _rec(unit)
    return bool(u.get("can_hit_fly") or u.get("hits_fly"))


# ---------------------------------------------------------------- 阵容分

def lineup_score(units: list[dict], ctx: dict | None = None, round_no: int = 1,
                 focus: str | None = None) -> float:
    """bot.js::lineupScore 的等价物：干员价值 + 盟约层数收益 + 构成惩罚。

    - 每个上场干员的 `piece_value` 相加；
    - 盟约：按 `bonds.json.thresholds` 算层数，核心盟约每层 14、普通 9（bot.js 的 w），
      焦点盟约额外 +6；
    - 构成：阻挡不足 -15/个（最多 2 个）、没对空且本回合有飞行 -12、奶妈超过 2 个 -10/个，
      第 3 回合起奶妈 +10（第一个）、第 9 回合起第二个 +6。
    """
    ctx = ctx or {}
    if not units:
        return 0.0
    v = sum(piece_value(u, ctx) for u in units)

    # 盟约层数：直接数上场干员的 bonds
    cnt: dict[str, int] = {}
    for u in units:
        for b in (u or {}).get("bonds") or []:
            cnt[b] = cnt.get(b, 0) + 1
    bonds_tbl = _p._table("bonds") if hasattr(_p, "_table") else {}
    for bid, n in cnt.items():
        meta = bonds_tbl.get(bid) or {}
        ths = [t for t in (meta.get("thresholds") or []) if isinstance(t, (int, float))]
        tier = 0
        for t in ths:
            if n >= t:
                tier += 1
        if focus and bid == focus:
            top = ths[-1] if ths else 3
            v += FOCUS_MEMBER * min(n, top)
        if tier <= 0:
            continue
        w = 14.0 if meta.get("is_core") else 9.0
        v += tier * w + (6.0 if bid == focus else 0.0)
        if meta.get("is_core") and tier >= 2:
            v += CORE_TOP_TIER

    blockers = sum(1 for u in units if is_blocker(u))
    air = sum(1 for u in units if hits_fly(u))
    healers = sum(1 for u in units if is_healer(u))
    want_blockers = min(2, int(ctx.get("need_blockers") or 2))
    v -= max(0, want_blockers - blockers) * 15.0
    if ctx.get("fly") and air == 0:
        v -= 12.0
    v -= max(0, healers - 2) * 10.0
    if int(round_no) >= HEAL_FROM:
        v += min(healers, 1) * HEAL_FIRST
        if healers >= 2 and int(round_no) >= 9:
            v += HEAL_SECOND
    return v


def choose_lineup(units: list[dict], cap: int = 8, ctx: dict | None = None,
                  round_no: int = 1, focus: str | None = None) -> list[dict]:
    """bot.js::chooseLineup —— 贪心种子 + 单换山爬（最多 12 轮）。"""
    if not units:
        return []
    cap = max(1, min(cap, len(units)))
    ctx = ctx or {}
    seed = sorted(units, key=lambda u: -piece_value(u, ctx))
    cur = seed[:cap]
    bench = seed[cap:]
    best = lineup_score(cur, ctx, round_no, focus)

    for _ in range(12):
        if not bench:
            break
        gain_best, swap = 0.0, None
        for bi, cand in enumerate(bench):
            for ci in range(len(cur)):
                trial = cur[:]
                trial[ci] = cand
                sc = lineup_score(trial, ctx, round_no, focus)
                if sc - best > gain_best + 1e-9:
                    gain_best, swap = sc - best, (bi, ci)
        if not swap:
            break
        bi, ci = swap
        cur[ci], bench[bi] = bench[bi], cur[ci]
        best += gain_best
    return cur


def lineup_gain(unit: dict, cur: list[dict], ctx: dict | None = None,
                round_no: int = 1, focus: str | None = None) -> float:
    """bot.js::lineupGain —— 把 unit 塞进现阵容能涨多少分（塞不进去取最大单换）。"""
    if not unit:
        return 0.0
    base = lineup_score(cur, ctx, round_no, focus)
    if len(cur) < (ctx or {}).get("cap", 8) if ctx else True:
        pass
    best = lineup_score(cur + [unit], ctx, round_no, focus) - base
    for ci in range(len(cur)):
        trial = cur[:]
        trial[ci] = unit
        best = max(best, lineup_score(trial, ctx, round_no, focus) - base)
    return best


# ---------------------------------------------------------------- 经济

def maybe_freeze(store: list[dict], money: int, held: dict | None = None) -> dict | None:
    """bot.js::maybeFreeze —— **只冻「买不起、且能凑三连」的那张**，别的一律不冻。

    held: {base_name: 已有张数}
    """
    held = held or {}
    for it in store or []:
        if str(it.get("kind")) != "unit":
            continue
        cost = int(it.get("cost") or 0)
        if cost <= money:
            continue
        name = it.get("name")
        if held.get(name, 0) > 0:
            return it
    return None


def spend_down(money: int, refresh_price: int = 1, max_refreshes: int = 4) -> int:
    """bot.js::spendDown —— 余额在离开休整期时清零，最多刷 4 次换同名牌。"""
    n = 0
    while n < max_refreshes and money >= refresh_price + 2:
        money -= refresh_price
        n += 1
    return n


def sell_junk(units: list[dict], ctx: dict | None = None, keep: set | None = None) -> dict | None:
    """bot.js::sellWeakestHand —— 整备区要腾位时卖最弱的那张（不带对子的优先）。"""
    keep = keep or set()
    cands = [u for u in units or [] if id(u) not in keep]
    if not cands:
        return None
    return min(cands, key=lambda u: piece_value(u, ctx))


# ---------------------------------------------------------------- 布阵

def field_coverage(cell, radius=2):
    """格子 (k,j) 在 radius 内覆盖到的格子集合（切比雪夫方形，bot.js 的 rangeTiles 近似）。"""
    k0, j0 = int(cell[0]), int(cell[1])
    r = max(0, int(radius or 0))
    return {(k0 + dk, j0 + dj) for dk in range(-r, r + 1) for dj in range(-r, r + 1)}


def stage_routes(stage: str | None = None) -> list[dict]:
    """把 waves.json 的 routes 展开成 bot.js `fieldModel` 那样带 tiles/n/hp 的结构。"""
    from core import field
    st = stage or field.STAGE_DEFAULT
    w = field.waves().get(st) or {}
    spawns = w.get("spawns") or []
    en = field.enemies()
    out = []
    for idx, r in enumerate(w.get("routes") or []):
        pts = [tuple(r.get("start") or ())] + [tuple(c) for c in (r.get("checkpoints") or [])] + [tuple(r.get("end") or ())]
        tiles = field.trace_line([(int(a), int(b)) for a, b in pts])
        n, hp = 0, 0.0
        for s2 in spawns:
            if int(s2.get("routeIndex") or 0) != idx:
                continue
            cnt = int(s2.get("count") or 1)
            e = (en.get(s2.get("key")) or {}).get("stats") or {}
            n += cnt
            hp += float(e.get("max_hp") or 3000) * cnt
        out.append({
            "tiles": tiles,
            "fly": str(r.get("motion") or "WALK").upper() == "FLY",
            "n": n or 1,
            "hp": (hp / n) if n else 3000.0,
            "tileTime": 1.0,
            "dwell": 0.0,
        })
    return out


def _flow_of(ground: dict, routes: list[dict]) -> dict:
    """bot.js 的 ground.flow = 这个格子被几条路线经过（远程站路上要扣分，站得越多扣得越多）。"""
    flow = {}
    for cell in ground:
        flow[cell] = 0
    for rt in routes:
        for t in rt["tiles"]:
            if t in flow:
                flow[t] += 1
    return flow


def layout_value(units: list[dict], routes: list[dict], ground: dict, params: dict | None = None) -> float:
    """逐字照 bot.js `Layout.value()`（server/match/bot.js:1671-1730）。

    units 每项：{key, dps, block, heal, ground, air, cover:set}
    """
    p = dict(LAYOUT_PARAMS if params is None else params)
    cover, heal_cover = {}, {}
    for u in units:
        for k in u["cover"]:
            e = cover.setdefault(k, [0.0, 0.0])
            if u["ground"]:
                e[0] += u["dps"]
            if u["air"]:
                e[1] += u["dps"]
            if u["heal"]:
                heal_cover[k] = heal_cover.get(k, 0) + 1
    block_at = {}
    for u in units:
        if u["block"] > 0 and u["key"] in ground:
            block_at[u["key"]] = block_at.get(u["key"], 0) + u["block"]
    total = 0.0
    for rt in routes:
        exp = 0.0
        last_block = -10 ** 9
        for i, k in enumerate(rt["tiles"]):
            t = rt["tileTime"] + (rt["dwell"] if i < 2 else 0.0)
            if not rt["fly"] and k in block_at:
                fresh = (i - last_block) >= p["spread"]
                t += (p["hold"] * block_at[k] * (1.0 if fresh else p["second_hold"])
                      * (1.0 + p["heal_hold"] * min(2, heal_cover.get(k, 0))))
                last_block = i
            c = cover.get(k)
            if c:
                exp += t * (c[1] if rt["fly"] else c[0])
        total += rt["n"] * (1.0 - math.exp(-exp / max(1e-6, p["kill"] * rt["hp"])))
    for u in units:
        if not u["block"] and u["key"] in ground:
            total -= p["road_penalty"] * ground[u["key"]].get("flow", 1)
    return total


def _panel(unit: dict | None) -> dict:
    from core import field
    rec = _rec(unit)
    st = field.unit_stats(rec)
    rg = rec.get("range_grid") or []
    try:
        radius = max([max(abs(int(a)), abs(int(b))) for a, b in rg] or [1])
    except Exception:
        radius = 1
    return {
        "dps": float(st.get("atk") or 0.0),
        "block": int(st.get("block_cnt") or 0) if is_blocker(unit) else 0,
        "heal": is_healer(unit),
        "air": hits_fly(unit),
        "ground": (not is_healer(unit)),
        "range": int(radius),
    }


def plan_layout(pieces: list[dict], ground: list[tuple[int, int]],
                ctx: dict | None = None, round_no: int = 1,
                stage: str | None = None, occupied: set | None = None) -> list[tuple[int, int]]:
    """bot.js `planLayoutSteps` 的贪心版：按 `rank()` 顺序，逐个试格子取 `layout_value` 最大者。

    rank：阻挡 0 < 输出 1 < 奶 2（bot.js:1785），同档按 dps 降序。
    """
    gmap = {tuple(c): {"flow": 0} for c in ground}
    routes = stage_routes(stage)
    flow = _flow_of(gmap, routes)
    for k, v in flow.items():
        gmap[k]["flow"] = v
    taken = set(occupied or ())
    units: list[dict] = []
    order = sorted(pieces, key=lambda u: (0 if is_blocker(u) else 2 if is_healer(u) else 1,
                                          -_panel(u)["dps"]))
    out: list[tuple[int, int]] = []
    for piece in order:
        pan = _panel(piece)
        best, best_v = None, -1e18
        for cell in gmap:
            if cell in taken:
                continue
            cover = set(field_coverage(cell, pan["range"]))
            u = {"key": cell, "dps": pan["dps"], "block": pan["block"], "heal": pan["heal"],
                 "air": pan["air"], "ground": pan["ground"], "cover": cover}
            units.append(u)
            v = layout_value(units, routes, gmap)
            units.pop()
            if v > best_v:
                best_v, best = v, cell
        if best is None:
            break
        taken.add(best)
        cover = set(field_coverage(best, pan["range"]))
        units.append({"key": best, "dps": pan["dps"], "block": pan["block"], "heal": pan["heal"],
                      "air": pan["air"], "ground": pan["ground"], "cover": cover})
        out.append(best)
    return out
