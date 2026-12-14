"""策略层：纯函数决策，不碰屏幕、不碰设备。

三条铁律（照开源复刻项目的做法定的，理由写在 docs/借鉴-开源复刻.md）：

1. **只读 priors.json**。数字带来源，代码里不另写死常量。
2. **入参是 state dict，出参是动作列表**。同样的 state 必然得到同样的 plan——
   没有 RNG、不读时间、不看别的席位。这样才能拿历史局面离线回放测试。
3. **bot 是地板**。`plan()` 给的是建议，执行层（flows）可以覆盖；反过来不行。

state 结构（`state_from_screen()` 负责组装，其余函数一律不能自己截图）：

    {
      "round":  int,                 # 第几回合
      "money":  int,                 # 当前资金
      "level":  int,                 # 调度中心等级，0 起
      "level_cost": int | None,      # 升到下一级要多少
      "lp": [cur, max],              # 目标生命
      "deployed": [{"name": str, "k": int, "j": int}],
      "bench":    [{"name": str, "x": int, "y": int}],
      "store":    [{"idx": int, "name": str, "cost": int, "kind": "unit"|"equip"}],
      "bonds":  {str: int},          # 盟约名 → 层数
      "band":   str | None,          # 策略 id，如 band_amiya
    }

动作 dict 一律 `{"op": ..., ...}`，交给 core/flows.py 执行，参见 ACTIONS.md。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

PRIORS_PATH = Path(__file__).resolve().parent / "priors.json"
_cache: dict | None = None


def load_priors() -> dict:
    """读 priors.json（带缓存）。"""
    global _cache
    if _cache is None:
        _cache = json.loads(PRIORS_PATH.read_text(encoding="utf-8"))
    return _cache


# ---------------- 先验表查询 ----------------

def band_strength(band_id: str | None, difficulty: str = "normal") -> float:
    """策略强度权重。终极难度才放大，其它难度一律 1（与复刻项目同口径）。

    ((mean + 0.7*(s-mean)) / 50) ** 6 —— 收缩 + 六次方，让强策略拉开距离。
    """
    if difficulty != "abyss":
        return 1.0
    p = load_priors()["bands"]
    f = p["formula"]
    s = p["strength"].get(band_id, f["mean"])
    return round(((f["mean"] + f["shrink"] * (s - f["mean"])) / 50) ** f["power"], 4)


def band_name(band_id: str | None) -> str | None:
    p = load_priors()["bands"]
    return p["name_cn"].get(band_id) or p["name_cn_unverified"].get(band_id)


def lp_weight(lp: int, difficulty: str = "normal") -> float:
    """生命越低越怂（越倾向拿加生命的策略）。终极难度立方放大。"""
    e = 3 if difficulty == "abyss" else 2
    return float(max(1, (lp - 18) ** e))


def focus_share(bond_id: str | None) -> float | None:
    """某盟约作为最终主线的通关率（%）。None = 从没统计到，不等于 0。"""
    return load_priors()["focus"]["share"].get(bond_id)


def income_of(round_no: int) -> int:
    """第 round_no 回合开始时发的钱。原表是 0 基：income[0]=0（回合 0 不存在），
    income[1]=4 → 回合 1 拿 4 块。实测核对过 1=4 / 3=6 / 4=7。"""
    inc = load_priors()["economy"]["income"]
    i = max(0, int(round_no))
    return inc[i] if i < len(inc) else inc[-1]


def buy_price(tier: int) -> int:
    return load_priors()["economy"]["buy_price"].get(str(tier), 3)


# ---------------- 静态数据表（由 tools/export_ref.py 从复刻仓库导出） ----------------

DATA_DIR = Path(__file__).resolve().parent.parent / "assets" / "data"
_tables: dict[str, dict] = {}

# 以下常量逐个对应 server/match/bot.js 里同名常量，改了要在注释里写新来源
TIER_POWER = [0.0, 10.0, 12.5, 15.0, 18.0, 21.5, 25.0]   # bot.js:TIER_POWER
# ↓↓↓ 以下常量直接照抄 D:\_ref\Stronghold-Protocol\server\match\bot.js，不要自己调
LEVEL_TARGET = [1, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 5, 5, 5, 5, 5]   # bot.js:198 index=回合
BOT_MAX_LEVEL = 5                                                   # bot.js:199
BUY_FULL_MIN = 8.0                                                  # bot.js:169 场上满员时的买入门槛
MAX_PAIRS = 4                                                       # bot.js:178

CORE_MEMBER = 10.0        # bot.js:CORE_MEMBER
MAX_PAIRS = 4             # bot.js:MAX_PAIRS
ENGINE_BONUS = 10.0       # bot.js:ENGINE_BONUS
ARMOR_WEIGHT = 10.0       # bot.js:ARMOR_WEIGHT
DIY_PIECE_BONUS = 12.0    # bot.js:DIY_PIECE_BONUS

P_CANT_AFFORD = -1000.0
P_PRICE_BIAS = 0.5        # [MODIFIED] 原版没有价格项；同分时让便宜的先买，权 0.5 不压过价值差


def _table(name: str) -> dict:
    """读 assets/data/<name>.json（带缓存）。缺文件返回 {}，不抛。"""
    if name not in _tables:
        p = DATA_DIR / f"{name}.json"
        _tables[name] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    return _tables[name]


def _base_name(raw) -> str:
    """「角峰·谢拉格 坚守」→「角峰」。卡面名字是「名·盟约 子职业」。

    入参容忍 tuple/list（整备区像素块检测结果误传进来时别炸）——
    2026-12-08 实测踩过：bench 传了 [(cx,cy,w,h)] 直接 AttributeError。
    """
    if isinstance(raw, (tuple, list)):
        raw = next((x for x in raw if isinstance(x, str)), "")
    if not isinstance(raw, str):
        raw = "" if raw is None else str(raw)
    return raw.split("·")[0].split()[0].strip() if raw.strip() else ""


_unit_index: dict[str, dict] | None = None


def unit_by_name(name: str) -> dict | None:
    """名字 → 干员记录。同名优先基础款（is_golden=False），再取 tier 低的。

    精确匹配优先；匹配不上再做**后缀模糊**（OCR 会把卡下方的图标文字连进名字，
    例如「雪祀之衣」读成「品雪祀之衣」）。取最长的那条后缀。
    全都不沾返回 None —— 不猜、不当成 1 阶。
    """
    rec = _lookup(name, _table("units"), _unit_index_of)
    return rec


_item_index: dict[str, dict] | None = None


def _unit_index_of() -> dict[str, dict]:
    global _unit_index
    if _unit_index is None:
        idx: dict[str, dict] = {}
        for u in _table("units").values():
            key = u["name"]
            old = idx.get(key)
            if old is None or (old["is_golden"] and not u["is_golden"]) or (
                    old["is_golden"] == u["is_golden"] and u["tier"] < old["tier"]):
                idx[key] = u
        _unit_index = idx
    return _unit_index


def _item_index_of() -> dict[str, dict]:
    global _item_index
    if _item_index is None:
        idx: dict[str, dict] = {}
        for it in _table("items").values():
            key = it["name"]
            old = idx.get(key)
            if old is None or (it.get("tier") or 9) < (old.get("tier") or 9):
                idx[key] = it
        _item_index = idx
    return _item_index


def _lookup(name: str, table: dict, index_of) -> dict | None:
    """精确 → 后缀模糊。两张表共用同一套匹配规则。"""
    key = _base_name(name)
    if not key:
        return None
    idx = index_of()
    if key in idx:
        return idx[key]
    best_name, best_len = None, 0
    for cand in idx:
        if len(cand) >= 2 and key.endswith(cand) and len(cand) > best_len:
            best_name, best_len = cand, len(cand)
    return idx[best_name] if best_name else None


def item_by_name(name: str) -> dict | None:
    """装备名 → 记录。同样带后缀模糊。"""
    return _lookup(name, _table("items"), _item_index_of)


def classify_card(name: str) -> tuple[str | None, dict | None]:
    """卡名 → ("unit"|"equip"|None, 记录)。认不出的返回 (None, None)。"""
    u = unit_by_name(name)
    if u:
        return "unit", u
    it = item_by_name(name)
    if it:
        return "equip", it
    return None, None


def bond_id_of(name_or_id: str) -> str | None:
    """盟约中文名或 bondId → bondId。对不上返回 None。"""
    bonds = _table("bonds")
    if name_or_id in bonds:
        return name_or_id
    for bid, b in bonds.items():
        if b.get("name") == name_or_id:
            return bid
    return None


def power(unit: dict) -> float:
    """bot.js:power —— 阶位强度，金色 ×1.9。"""
    t = max(1, min(6, int(unit.get("tier") or 1)))
    p = TIER_POWER[t]
    return p * 1.9 if unit.get("is_golden") else p


# ---------------- bot.js:traitsOf / engineFor / planUnitWeight 的移植 ----------------
# 这三项之前被我以「没有战场模型」为由砍掉。实际上只要 garrisons.json(344条) 和
# aiPlan.js(115行) 就能算，数据一直在仓库里。公式逐行对应 server/match/bot.js。

LAYER_TRAIT_RE = re.compile(r"BOND|LAYER")                    # bot.js:LAYER_TRAIT_RE
ECON_TRAIT_RE = re.compile(r"GOLD|REFRESH|COIN")              # bot.js:ECON_TRAIT_RE
RECURRING_EVENTS = frozenset({"SERVER_PREP_START", "SERVER_PREP_FIN", "SERVER_REFRESH_SHOP"})
GAIN_EVENT = "SERVER_GAIN"
LAYER_ADD_RE = re.compile(r"层数\+")                            # bot.js:engineFor
SELF_BOND_RE = re.compile(r"自身(所属|已激活)的?盟约")
PLAN_UNIT_SHARE = 0.25        # bot.js:PLAN_UNIT_SHARE（只用在 unitBase，不用于 buyScore）

_traits_cache: dict[str, dict] = {}


def sort_hand(items) -> list:
    """按游戏手牌的排列规则排序：**先等级，再名称**（从左到右）。

    `User said (m04341)`：「手牌是固定的不会自己位移，可以写一个 sort() 函数
    干员从左到右先按等级，再按名称排序」——游戏自己就是这么排的，所以照着排一遍，
    就能把「第几个槽位」和「是哪个干员」对上号。

    items 每项需要 name（可缺）与 level（可缺，缺就按 1 算）；返回新列表，不改入参。
    名称按中文码位比较（等价于游戏内的字典序），未知名字排在已知名字之后。
    """
    def key(it):
        try:
            lv = int(it.get("level") or 1)
        except (TypeError, ValueError):
            lv = 1
        name = it.get("name")
        return (lv, 0 if name else 1, name or "")

    return sorted(items or [], key=key)


def traits_of(unit: dict) -> dict:
    """bot.js:traitsOf —— 特质普查：recurring=每回合/刷新重复叠层，gain=获得时叠层，econ=经济。"""
    hit = _traits_cache.get(unit["id"])
    if hit is not None:
        return hit
    t = {"recurring": 0, "gain": 0, "econ": 0}
    garrisons = _table("garrisons")
    for gid in unit.get("garrison_ids") or []:
        g = garrisons.get(gid)
        ek = g.get("effect_key") if g else None
        if not isinstance(ek, str):
            continue
        ev = g.get("event_type")
        if LAYER_TRAIT_RE.search(ek) and ev in RECURRING_EVENTS:
            t["recurring"] += 1
        elif LAYER_TRAIT_RE.search(ek) and ev == GAIN_EVENT:
            t["gain"] += 1
        elif ECON_TRAIT_RE.search(ek) and ev != "IN_BATTLE":
            t["econ"] += 1
    _traits_cache[unit["id"]] = t
    return t


def engine_for(unit: dict, bond_id: str | None) -> bool:
    """bot.js:engineFor —— 这个干员给某个盟约叠层吗（引擎位）。"""
    if not bond_id:
        return False
    bond = _table("bonds").get(bond_id)
    name = (bond or {}).get("name")
    own = unit.get("bonds") or []
    garrisons = _table("garrisons")
    for gid in unit.get("garrison_ids") or []:
        g = garrisons.get(gid)
        if not g or g.get("event_type") == GAIN_EVENT:
            continue
        text = g.get("desc") or ""
        if not LAYER_ADD_RE.search(text):
            continue
        if (name and f"【{name}】" in text) or (SELF_BOND_RE.search(text) and bond_id in own):
            return True
    return False


def plan_unit_weight(unit: dict, ctx: dict) -> float:
    """bot.js:planUnitWeight(buying=True) —— 把「顾问计划」换成 ctx 里的 plan。

    原版靠 externalAI 下发计划（keep/sell/buy + 盟约优先级 + placements）。我们没有
    外部计划，等价物就是 policy 自己定的主线/副线，见 _build_ctx 里 plan 的构造。
    """
    plan = ctx.get("plan") or {}
    own = unit.get("bonds") or []
    base = unit["base_id"]
    copies = ctx["copies"].get(base, 0)
    # planCopyUseful：非金卡 + 手上没有金卡 + （能合并 或 计划里用得上）
    mergeable = int(unit.get("merge_num") or 1) > 1
    wanted = any(b["id"] in own for b in plan.get("bonds") or [])
    if unit["is_golden"] or not (mergeable or wanted):
        return 0.0
    # 原版这里还有 planBuyTarget 的 +24，但那要求外部 AI 在 p.buy 里点名要买这张。
    # 我们没有外部计划，凭空 +24 会让每张卡都白拿 24 分，所以只保留有据的盟约价值。
    w = 0.0
    for b in plan.get("bonds") or []:
        if b["id"] in own:
            w += float(b["priority"]) * 6.0   # priority 1..5 → 6..30
    return w


def _build_ctx(state: dict) -> dict:
    """把局面 dict 折成打分需要的上下文。纯函数。"""
    bonds_t = _table("bonds")
    bench = state.get("bench") or []
    deployed = state.get("deployed") or []
    names = [(u.get("name") if isinstance(u, dict) else u) for u in list(bench) + list(deployed)]

    copies: dict[str, int] = {}
    bases: set[str] = set()
    for n in names:
        r = unit_by_name(n)
        if not r:
            continue
        b = r["base_id"]
        copies[b] = copies.get(b, 0) + 1
        bases.add(b)

    # roles 只统计场上（bot.js 的 ctx.roles 也是数 board，不含 bench）
    roles = {"blockers": 0, "anti_air": 0, "healers": 0}
    for n in [(u.get("name") if isinstance(u, dict) else u) for u in deployed]:
        r = unit_by_name(n)
        if not r:
            continue
        if r["is_blocker"]:
            roles["blockers"] += 1
        if r["hits_fly"]:
            roles["anti_air"] += 1
        if r["is_healer"]:
            roles["healers"] += 1

    counts: dict[str, int] = {}
    for cn, n in (state.get("bonds") or {}).items():
        bid = bond_id_of(str(cn))
        if bid:
            counts[bid] = int(n)

    focus = bond_id_of(str(state["focus"])) if state.get("focus") else None
    second = bond_id_of(str(state["second"])) if state.get("second") else None

    # 原版这里的 plan 由 externalAI 下发；我们自造：主线 priority 5、副线 3、其余有层数的 1
    plan_bonds: list[dict] = []
    if focus:
        plan_bonds.append({"id": focus, "priority": 5})
    if second and second != focus:
        plan_bonds.append({"id": second, "priority": 3})
    for bid, n in counts.items():
        if n > 0 and bid not in (focus, second):
            plan_bonds.append({"id": bid, "priority": 1})
    plan = {"bonds": plan_bonds[:8], "buy": [], "keep": [], "sell": []}   # 原版上限 8 个盟约

    return {
        "copies": copies,
        "bases": bases,
        "pairs": sum(1 for v in copies.values() if v >= 2),
        "roles": roles,
        "counts": counts,
        "bonds": bonds_t,
        "focus": focus,
        "second": second,
        "plan": plan,
        "fly": bool(state.get("fly")),
    }


def bond_value(unit: dict, ctx: dict) -> tuple[float, list[str]]:
    """bot.js:bondValue —— 这张卡能带来多少盟约价值。"""
    v, why = 0.0, []
    focus, second = ctx["focus"], ctx["second"]
    committed = bool(focus) and ctx["counts"].get(focus, 0) >= 3
    for bid in unit.get("bonds") or []:
        bond = ctx["bonds"].get(bid)
        if not bond:
            continue
        n = ctx["counts"].get(bid, 0)
        th = bond.get("thresholds") or [bond.get("active_count") or 2]
        w = 1.4 if bond.get("is_core") else 1.0
        v += (2 + n * 2) * w
        if (n + 1) in th:
            v += 10 * w
            why.append(f"「{bond.get('name') or bid}」再 +1 就过线 {th}")
        elif any(t > n + 1 and t - (n + 1) <= 1 for t in th):
            v += 3 * w
            why.append(f"「{bond.get('name') or bid}」还差 2 层过线")
        if bond.get("threshold_template") == "count_threshold_downward" and n > 0:
            v -= 12          # 独行：来第二个反而破功
        if bid == focus:
            v += 10
            why.append("主线盟约成员")
            if bond.get("is_core") and 2 <= n < th[-1]:
                v += CORE_MEMBER
        elif bid == second:
            v += 4
        elif committed and bond.get("is_core") and (n + 1) not in th:
            v -= 4
    return v, why


def score_store_item(item: dict, state: dict, ctx: dict | None = None) -> tuple[float, list[str]]:
    """给商店一张卡打分。返回 (分, 理由列表)。纯函数。

    公式照 server/match/bot.js:buyScore 移植，只砍掉了需要战场模型的项
    （planUnitWeight / engineFor / traitsOf / armorFit —— 我们没有敌人路线模型）。
    """
    ctx = ctx or _build_ctx(state)
    name = item.get("name") or ""
    cost = int(item.get("cost") or 0)
    money = int(state.get("money") or 0)
    rnd = int(state.get("round") or 1)

    if cost > money:
        return P_CANT_AFFORD, [f"买不起（{cost} > {money}）"]

    # 卡名 → 干员/装备。item["kind"] 只是提示，以数据表查得到为准。
    kind, rec = classify_card(name)
    if kind is None:
        kind = item.get("kind") or "unit"
    if kind == "equip":
        per = load_priors()["economy"]["equip_per_unit"]
        n_field = len(state.get("deployed") or [])
        if n_field and n_field * per > n_field:
            return round(10.0 - cost * P_PRICE_BIAS, 2), [
                f"场上 {n_field} 人可挂装备（{rec['name'] if rec else name}）"]
        return round(0.0 - cost * P_PRICE_BIAS, 2), ["暂时没人能挂"]

    unit = rec if kind == "unit" else unit_by_name(name)
    if unit is None:
        return 0.0, [f"「{name}」在干员表和装备表里都查不到（OCR 错或名字没对上），按 0 分"]

    s = power(unit) * 0.6 + plan_unit_weight(unit, ctx)
    why = [f"{unit['tier']} 阶{'金' if unit['is_golden'] else ''}，基础强度 {power(unit):.1f}"]
    base = unit["base_id"]
    boss_round = int(load_priors()["economy"].get("boss_round") or 14)   # 决战回合起不再叠层

    # 特质普查（bot.js:1267）：叠层引擎类卡在前期值钱
    tr = traits_of(unit)
    if rnd <= 11:
        s += tr["recurring"] * 3 + tr["gain"] * 2 + tr["econ"] * (2 if rnd <= 7 else 0)
        if tr["recurring"]:
            why.append(f"每回合叠层 ×{tr['recurring']}")
        elif tr["gain"]:
            why.append(f"获得时叠层 ×{tr['gain']}")
        if tr["econ"]:
            why.append(f"经济特质 ×{tr['econ']}")

    # 引擎位（bot.js:1268）：给主线盟约叠层的干员
    is_engine = rnd < boss_round and engine_for(unit, ctx["focus"])
    if is_engine:
        s += ENGINE_BONUS
        why.append(f"「{ctx['focus']}」的叠层引擎")

    # 合并进度
    if not unit["is_golden"]:
        copies = ctx["copies"].get(base, 0)
        if copies > 0:
            need = unit["merge_num"]
            if copies + 1 >= need:
                s += 30
                why.append(f"同名已 {copies} 张，再买就三合一（{copies + 1}/{need}）")
            elif ctx["pairs"] < MAX_PAIRS and unit["tier"] <= 3:
                s += 6
                why.append(f"凑对子（同名 {copies} 张，已有 {ctx['pairs']} 对）")
            else:
                s += 1
            # bot.js:1279 —— 引擎位的对子/合并双倍值
            if is_engine:
                s += ENGINE_BONUS if copies + 1 >= need else ENGINE_BONUS / 2

    # 新盟约价值（已经在手的不重复算）
    if base not in ctx["bases"]:
        bv, bw = bond_value(unit, ctx)
        s += bv
        why.extend(bw)

    # 角色需求
    roles = ctx["roles"]
    if unit["is_blocker"] and roles["blockers"] < 2:
        s += 10
        why.append(f"缺阻挡（现 {roles['blockers']} < 2）")
    if unit["hits_fly"] and ctx["fly"] and roles["anti_air"] < 2:
        s += 8
        why.append(f"本关有飞行，对空不足（现 {roles['anti_air']}）")
    if unit["is_healer"]:
        h = roles["healers"]
        if h == 0 and rnd >= 3:
            s += 14
            why.append("还没有奶")
        elif h >= 2:
            s -= 14
            why.append(f"奶已经 {h} 个")
        elif h == 1 and rnd >= 8:
            s += 4
        else:
            s -= 3
    if unit["attack_kind"] == "none" and not unit["is_healer"]:
        s -= 4
        why.append("不攻击")

    return round(s - cost * P_PRICE_BIAS, 2), why


# ---------------- 计划 ----------------

UPGRADE_ROUNDS = (1, 3, 5, 7)   # 来源：skills/arknights-ws-economy（第 1/3/5/7 回合升本）


def plan_level(round_no: int) -> int:
    """bot.js:planLevel —— LEVEL_TARGET[回合]，封顶 BOT_MAX_LEVEL。"""
    i = min(len(LEVEL_TARGET) - 1, max(0, int(round_no)))
    return min(LEVEL_TARGET[i], BOT_MAX_LEVEL)


UPGRADE_PRICE = {1: 4, 2: 8, 3: 12, 4: 16, 5: 20}


def plan(state: dict) -> list[dict]:
    """照 bot.js 的 prep 流程排动作：升本 → 买卡（门槛 buyScore-price）→ 花光钱（刷新/冻结）→ 上场 → 就绪。

    关键不是我的直觉，而是 bot.js 的三条硬规则：
      1. levelUp：目标是 `LEVEL_TARGET[回合]`，且**只有场上人数够**（前 4 回合要摆满 deploy_cap，
         之后 6 个就够）才升本——先上人，再升店。
      2. buyScore 门槛：`sc = score - price`；**场上没满员时 sc += 8**，门槛是 3；满员时门槛 8。
         也就是说前期「买得起就买」，不是「比最弱那格强才买」。
      3. 钱在离开休整期时清零，所以买无可买时用刷新把它花掉。
    """
    pri = load_priors()
    eco = pri["economy"]
    money = int(state.get("money") or 0)
    r = int(state.get("round") or 1)
    level = int(state.get("level") or 1)
    bench = list(state.get("bench") or [])
    store = list(state.get("store") or [])
    free = list(state.get("free") or [])
    on_board = int(state.get("on_board") or 0)
    cap = int(state.get("deploy_cap") or 8)
    acts: list[dict] = []

    board_full = (len(bench) + on_board) >= cap

    # 1) 升本（bot.js:levelUp）
    target = plan_level(r)
    price = int(state.get("level_cost") or UPGRADE_PRICE.get(level, 4))
    board_ready = on_board >= (cap if r <= 4 else min(cap, 6))
    want_lv = False
    if price == 0:
        want_lv = True
    elif level < target and (board_ready or r >= 6):
        want_lv = True
    elif level < min(target + 1, BOT_MAX_LEVEL) and price <= 2 and board_ready:
        want_lv = True
    elif money >= price + 14:
        want_lv = True
    if want_lv and level < BOT_MAX_LEVEL and money >= price:
        acts.append({"op": "upgrade", "why": f"目标 {target} 级（第 {r} 回合），当前 {level} 级，钱 {money} ≥ {price}"
                                             + ("，场上人数够" if board_ready else "")})
        money -= price
        level += 1

    # 2) 买卡（bot.js:buyLoopSteps 的 best/bestS 判定）
    scored = []
    for it in store:
        sc, why = score_store_item(it, {**state, "money": money})
        cst = int(it.get("cost") or 0)
        s2 = sc - cst
        if not board_full:
            s2 += 8.0                      # bot.js: `if (!boardFull) sc += 8;`
        scored.append((s2, it, why))
    scored.sort(key=lambda t: (-t[0], t[1].get("idx", 0)))

    threshold = BUY_FULL_MIN if board_full else 3.0
    bought_idx = set()
    for s2, it, why in scored:
        if s2 < threshold:
            break
        cst = int(it.get("cost") or 0)
        if cst > money:
            continue
        if len(bench) >= eco["bench_size"]:
            acts.append({"op": "skip", "why": "整备区满了，先放人再买"})
            break
        acts.append({"op": "buy", "idx": it["idx"], "x": it.get("x"), "score": round(s2, 1),
                     "cost": cst, "card": it.get("name"), "why": "；".join(why)})
        bought_idx.add(it["idx"])
        money -= cst
        bench_n = len(bench) + 1

    # 3) 上场（先上人：空场必掉血）
    n_place = min(len(bench), len(free))
    try:
        from core import layout as _layout
        targets = _layout.plan_placement(n_place, ground=free)
    except Exception:
        targets = [tuple(c) for c in free[:n_place]]
    for i in range(min(n_place, len(targets))):
        k, j = targets[i]
        acts.append({"op": "place", "k": k, "j": j,
                     "why": f"整备区 {len(bench)} 人未上场，{len(free)} 个空格（通道优先）"})

    # 4) 花光钱（bot.js:spendDown）+ 冻结（bot.js:maybeFreeze，只冻能凑三连且买不起的）
    from core import brain as _brain
    refresh_price = int(eco.get("refresh_price") or 1)
    if not any(a["op"] == "buy" for a in acts):
        n_ref = _brain.spend_down(money, refresh_price)
        for i in range(n_ref):
            acts.append({"op": "refresh", "why": f"余额会被清空，第 {i + 1} 次刷新找同名牌（钱 {money - i * refresh_price}）"})
        money -= n_ref * refresh_price
        held = {}
        for b in bench:
            nm = (b or {}).get("name")
            if nm:
                held[nm] = held.get(nm, 0) + 1
        fz = _brain.maybe_freeze(store, money, held)
        if fz:
            acts.append({"op": "freeze", "idx": fz["idx"],
                         "why": f"买不起但能凑三连：{fz.get('name')}（{fz.get('cost')} 块）"})

    # 5) 就绪
    acts.append({"op": "ready", "why": f"第 {r} 回合动作排完（钱 {money}）"})
    return acts


def summarize(acts: list[dict]) -> str:
    """把计划拍成一行人话，便于 CLI 打印和日志留证。"""
    if not acts:
        return "（空计划）"
    out = []
    for a in acts:
        op = a["op"]
        if op == "buy":
            out.append(f"买#{a['idx']} {a.get('card')} ({a.get('score')})")
        elif op == "freeze":
            out.append(f"冻结#{a['idx']}")
        elif op in ("upgrade", "refresh", "ready", "warn", "skip"):
            out.append(op if op != "warn" else f"⚠{a.get('why')}")
        else:
            out.append(op)
    return " → ".join(out)


# ---------------- CLI ----------------
# 这一层不做任何识别：局面 dict 由调用方给。识别（OCR/模板）是另一件事，
# 缺 OCR 之前 state_from_screen() 只可能填 deployed/bench 两项，没意义。

def _demo_state() -> dict:
    return {
        "round": 3, "money": 6, "level": 0, "level_cost": 4, "lp": [21, 21],
        "deployed": [{"name": "角峰", "k": 5, "j": 4}],
        "bench": [{"name": "摆渡人", "x": 1222, "y": 868}],
        "store": [
            {"idx": 0, "name": "角峰·谢拉格 坚守", "cost": 2, "kind": "unit"},
            {"idx": 1, "name": "拜松·谢拉格 坚守", "cost": 2, "kind": "unit"},
        ],
        "bonds": {"坚守": 10},
        "band": "band_amiya",
    }


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    ap = argparse.ArgumentParser(prog="policy", description="纯函数策略层：喂局面，出动作")
    ap.add_argument("--state", help="局面 JSON 字符串")
    ap.add_argument("--state-file", help="局面 JSON 文件")
    ap.add_argument("--demo", action="store_true", help="用内置示例局面")
    ap.add_argument("--priors", action="store_true", help="打印先验表摘要")
    ap.add_argument("--json", action="store_true", help="输出 JSON 而不是人话")
    ap.add_argument("--difficulty", default="normal", choices=["normal", "abyss"])
    a = ap.parse_args(argv)

    if a.priors:
        p = load_priors()
        print(f"策略 {len(p['bands']['strength'])} 条，来源：{p['bands']['source'][:60]}…")
        top = sorted(p["bands"]["strength"].items(), key=lambda kv: -kv[1])[:5]
        for bid, s in top:
            print(f"  {bid:16s} {s:5.1f}  {band_name(bid) or '（中文名未核）'}  "
                  f"×{band_strength(bid, a.difficulty):.3f}")
        print(f"升本级上限 {p['level']['cap']}；收入曲线 {p['economy']['income'][:8]}")
        return 0

    if a.demo:
        st = _demo_state()
    elif a.state:
        st = json.loads(a.state)
    elif a.state_file:
        st = json.loads(Path(a.state_file).read_text(encoding="utf-8"))
    else:
        ap.print_help()
        return 2

    acts = plan(st)
    if a.json:
        print(json.dumps(acts, ensure_ascii=False, indent=1))
    else:
        print(summarize(acts))
        for x in acts:
            print("  ", x)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# ── 装备价值 ────────────────────────────────────────────────────────────────
# 依据：assets/data/items.json（116 条，字段 id/name/tier/price/sell_price/desc）。
# desc 里是自由文本，例如「攻击力+15%」「阻挡数+1，攻击力+20%，每次再部署时…」，
# 所以用「关键词 + 紧随的数字」抽收益，再按属性权重折算成和干员同一量纲的分。
_ITEM_BONUS_W = {
    "攻击力": 1.0, "攻击速度": 0.7, "防御力": 0.8, "法术抗性": 0.9,
    "生命上限": 0.7, "阻挡数": 3.2, "技力": 0.8, "再部署": 0.5,
    "护盾": 1.4, "回复": 0.9, "费用": 1.2,
}
_ITEMS = None


def _items():
    global _ITEMS
    if _ITEMS is not None:
        return _ITEMS
    import json, pathlib as _p
    m = {}
    try:
        d = json.load(open(_p.Path("assets/data/items.json"), encoding="utf-8"))
        for v in (d.values() if isinstance(d, dict) else d):
            m.setdefault(str(v.get("name")), []).append(v)
    except Exception:
        pass
    _ITEMS = m
    return _ITEMS


def equip_value(name, cost=None):
    """一件装备值多少分：属性收益折算 + 阶数 + 商店价（可直接套用公卖价）。

    `cost` 就是商店牌面上的价格；给的时候按 4 分/资金计入，
    这样「贵的东西更强」这条经验也会进模型，不用另建表。
    """
    import re
    rows = _items().get(str(name)) or []
    desc = (rows[0].get("desc") or "") if rows else ""
    tier = int(rows[0].get("tier") or 1) if rows else 1
    score = 6.0 * tier
    if cost is None and rows:
        prices = [r.get("price") for r in rows if r.get("price")]
        cost = min(prices) if prices else None
    if cost:
        score += 4.0 * float(cost)
    # 每个属性**只取一次最大值**：描述里同一个词会出现多次（「阻挡数+1，攻击力+20%……
    # 每次再部署时上述加成效果叠加」），逐次累加会把虹彩活血饮料顶到 77 分。
    # 百分比类（攻击/攻速/防御/法抗/生命）按「每 10% = 1 分」折算，避免 20% 直接变成 20 分。
    _PCT = {"攻击力", "攻击速度", "防御力", "法术抗性", "生命上限", "回复"}  # 回复是「每秒 75 点」这类绝对值，同样按 10 折一档
    for kw, w in _ITEM_BONUS_W.items():
        vals = []
        for mm in re.finditer(kw + r"[^0-9%]{0,6}(\d+(?:\.\d+)?)", desc):
            try:
                vals.append(float(mm.group(1)))
            except ValueError:
                pass
        if not vals:
            continue
        v = max(vals)
        if kw in _PCT:
            v /= 10.0
        # 单条收益封顶 12 分：避免「每秒回复 150 点」这种大数字把分值拉爆
        score += min(v * w, 12.0)
    return round(score, 2)
