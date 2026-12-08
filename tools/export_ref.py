"""从复刻仓库导出决策用的静态数据表（干员/盟约/策略/装备）。

数据来源：D:/_ref/Stronghold-Protocol/data/versions/act3autochess-v3_1_1/
（若该版本缺文件则回退 act3autochess-v3_1；再缺就用 data/ 根目录）

只导出 policy.py 决策要用的字段，不搬整包（整包 1.8MB×4 没必要进仓库）。

用法：
    python tools/export_ref.py
    python tools/export_ref.py --src "D:/_ref/Stronghold-Protocol" --out assets/data
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

VERSION_CANDIDATES = ("act3autochess-v3_1_1", "act3autochess-v3_1", "")


def pick_srcroot(ref: Path) -> Path:
    """挑出含有 chess.json 的版本目录。"""
    for ver in VERSION_CANDIDATES:
        p = ref / "data" / "versions" / ver if ver else ref / "data"
        if (p / "chess.json").exists():
            return p
    raise SystemExit(f"{ref} 下找不到 chess.json，--src 指错了？")


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def slim_unit(cid: str, c: dict) -> dict | None:
    """裁成决策字段。名字为空或不是干员（装备/召唤物）的丢掉。"""
    name = (c.get("name") or "").strip()
    if not name or not c.get("charId"):
        return None
    st = c.get("stats") or {}
    atk_kind = c.get("attackKind") or "none"
    dmg = c.get("dmgType") or "phys"
    # 三条判定跟 bot.js 保持一致（bot.js:isHealer / isBlocker / hitsFly）
    is_healer = dmg == "heal" or atk_kind == "heal"
    is_blocker = (
        (c.get("position") or "").upper() == "MELEE"
        and int(st.get("blockCnt") or 0) > 0
        and atk_kind != "none"
    )
    hits_fly = bool(c.get("canHitFly")) and not is_healer and atk_kind != "none"
    return {
        "id": cid,
        "base_id": c.get("baseId") or cid,
        "name": name,
        "tier": int(c.get("tier") or 1),
        "price": int(c.get("price") or 3),
        "sell_price": int(c.get("sellPrice") or 1),
        "merge_num": int(c.get("upgradeNum") or 3),
        "is_golden": bool(c.get("isGolden")),
        "bonds": list(c.get("bonds") or []),
        "garrison_ids": list(c.get("garrisonIds") or []),
        "profession": c.get("profession"),
        "sub_profession": c.get("subProfessionName"),
        "position": c.get("position"),
        "range_id": c.get("rangeId"),
        "range_grid": c.get("rangeGrid"),      # armorFit / planLayout 要用
        "attack_kind": atk_kind,
        "dmg_type": dmg,
        "can_hit_fly": bool(c.get("canHitFly")),
        "is_healer": is_healer,
        "is_blocker": is_blocker,
        "hits_fly": hits_fly,
        "stats": {
            "max_hp": st.get("maxHp"),
            "atk": st.get("atk"),
            "def": st.get("def"),
            "res": st.get("res"),
            "block_cnt": st.get("blockCnt"),
            "cost": st.get("cost"),
        },
    }


def slim_bond(bid: str, b: dict) -> dict:
    return {
        "id": bid,
        "name": (b.get("name") or "").strip(),
        "is_core": bool(b.get("isCore")),
        "thresholds": list(b.get("thresholds") or []),
        "active_count": b.get("activeCount"),
        "threshold_template": b.get("thresholdTemplate"),
        "active_type": b.get("activeType"),
        "desc": (b.get("desc") or "").strip(),
    }


def slim_band(bid: str, b: dict) -> dict:
    return {
        "id": bid,
        "name": (b.get("name") or "").strip(),
        "life": b.get("life") or b.get("initialLife"),
        "desc": (b.get("desc") or "").strip(),
    }


def slim_item(iid: str, it: dict) -> dict | None:
    name = (it.get("name") or "").strip()
    if not name:
        return None
    return {
        "id": iid,
        "name": name,
        "tier": it.get("tier"),
        "price": it.get("price"),
        "sell_price": it.get("sellPrice"),
        "desc": (it.get("desc") or "").strip(),
    }


def slim_garrison(gid: str, g: dict) -> dict:
    """特质条目：traitsOf 靠 effect_key + event_type 分类，engineFor 靠 desc 认盟约名。"""
    return {
        "id": gid,
        "desc": (g.get("desc") or "").strip(),
        "event_type": g.get("eventType"),
        "effect_key": g.get("effectKey"),
        "effect_type": g.get("effectType"),
    }


def slim_enemy(k: str, e: dict) -> dict:
    st = e.get("stats") or {}
    return {
        "key": k,
        "name": (e.get("name") or "").strip(),
        "level": e.get("level"),
        "rank": e.get("rank"),
        "apply_way": e.get("applyWay"),
        "stats": {
            "max_hp": st.get("maxHp"),
            "atk": st.get("atk"),
            "def": st.get("def"),
            "res": st.get("res"),
            "move_speed": st.get("moveSpeed"),
            "weight": st.get("weight"),
        },
    }


def slim_stage(sid: str, s: dict) -> dict:
    return {"id": sid, "name": (s.get("name") or "").strip(),
            "weight": s.get("weight"), "modes": list(s.get("modes") or [])}


def slim_wave(wid: str, w: dict) -> dict:
    """只留布局要用的：路线、出怪上限、DP 节奏。"""
    return {
        "id": wid,
        "kind": w.get("kind"),
        "solo": bool(w.get("solo")),
        "boss_id": w.get("bossId"),
        "max_play_time": w.get("maxPlayTime"),
        "dp": w.get("dp"),
        "character_limit": w.get("characterLimit"),
        "move_multiplier": w.get("moveMultiplier"),
        "routes": w.get("routes"),
    }


def slim_choice(cid: str, c: dict) -> dict:
    """战术决策（波次间的三选一）。"""
    return {"id": cid, "name": (c.get("name") or "").strip(),
            "desc": (c.get("desc") or "").strip(),
            "choice_type": c.get("choiceType"), "effect_type": c.get("effectType"),
            "family": c.get("family"), "solo": bool(c.get("solo"))}


def slim_boss(bid: str, b: dict) -> dict:
    """假想敌（每局随机一个，血量按难度）。"""
    return {"id": bid, "name": (b.get("name") or "").strip(),
            "enemy_key": b.get("enemyKey"), "weight": b.get("weight"),
            "blood_point": b.get("bloodPoint")}


CONFIG_KEYS = ("economy", "bossHpScale", "bossOvertimeAfter", "bossOvertimeDrainPerSec",
               "lpCapPerRound", "finalAssault", "roundScores", "dp", "timers", "constants")


def dump(out: Path, name: str, rows: dict) -> None:
    (out / name).write_text(
        json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=r"D:/_ref/Stronghold-Protocol")
    ap.add_argument("--out", default="assets/data")
    args = ap.parse_args(argv)

    ref = Path(args.src)
    if not ref.exists():
        print(f"复刻仓库不在 {ref}", file=sys.stderr)
        return 1
    src = pick_srcroot(ref)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    print(f"数据源: {src}")

    # 干员：310 条里会有反复条目（a/b 成对=基础/金色），全留，用 is_golden 区分
    chess = load(src / "chess.json")
    units = {}
    for cid, c in chess.items():
        u = slim_unit(cid, c)
        if u:
            units[cid] = u
    (out / "units.json").write_text(
        json.dumps(units, ensure_ascii=False, indent=1), encoding="utf-8")

    bonds = {}
    bp = src / "bonds.json"
    if bp.exists():
        for bid, b in load(bp).items():
            bonds[bid] = slim_bond(bid, b)
    (out / "bonds.json").write_text(
        json.dumps(bonds, ensure_ascii=False, indent=1), encoding="utf-8")

    bands = {}
    bap = src / "bands.json"
    if bap.exists():
        for bid, b in load(bap).items():
            bands[bid] = slim_band(bid, b)
    (out / "bands.json").write_text(
        json.dumps(bands, ensure_ascii=False, indent=1), encoding="utf-8")

    items = {}
    ip = src / "items.json"
    if ip.exists():
        for iid, it in load(ip).items():
            s = slim_item(iid, it)
            if s:
                items[iid] = s
    (out / "items.json").write_text(
        json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")

    # ---- 补齐：气质/敌人/关卡/波次（之前被我砍掉，实际上全在仓库里）----
    garrisons, enemies, stages, waves = {}, {}, {}, {}
    for name, slim, store in (
        ("garrisons", slim_garrison, garrisons),
        ("enemies", slim_enemy, enemies),
        ("stages", slim_stage, stages),
        ("waves", slim_wave, waves),
    ):
        p = src / f"{name}.json"
        if not p.exists():
            continue
        for k, v in load(p).items():
            store[k] = slim(k, v)
        dump(out, f"{name}.json", store)

    # 战术决策 + 假想敌 + 配置（economy/血量/计时），这三张决定「这局怎么打」而不是「这张卡多强」
    choices, bosses = {}, {}
    if (src / "choices.json").exists():
        for k, v in load(src / "choices.json").items():
            choices[k] = slim_choice(k, v)
        dump(out, "choices.json", choices)
    if (src / "bosses.json").exists():
        for k, v in load(src / "bosses.json").items():
            bosses[k] = slim_boss(k, v)
        dump(out, "bosses.json", bosses)
    if (src / "config.json").exists():
        cfg = load(src / "config.json")
        dump(out, "config.json", {k: cfg[k] for k in CONFIG_KEYS if k in cfg})

    # 统计
    tiers = {}
    for u in units.values():
        tiers[u["tier"]] = tiers.get(u["tier"], 0) + 1
    print(f"干员 {len(units)}（金色 {sum(1 for u in units.values() if u['is_golden'])}）")
    print(f"  按阶: {dict(sorted(tiers.items()))}")
    print(f"  阻挡 {sum(1 for u in units.values() if u['is_blocker'])} / "
          f"对空 {sum(1 for u in units.values() if u['hits_fly'])} / "
          f"奶 {sum(1 for u in units.values() if u['is_healer'])}")
    print(f"盟约 {len(bonds)}（核心 {sum(1 for b in bonds.values() if b['is_core'])}）")
    print(f"策略 {len(bands)}")
    print(f"装备 {len(items)}")
    print(f"特质 {len(garrisons)} / 敌人 {len(enemies)} / 关卡 {len(stages)} / 波次 {len(waves)}")
    if garrisons:
        from collections import Counter as _C
        ev = _C(g["event_type"] for g in garrisons.values())
        print(f"  特质事件类型: {dict(ev)}")
    print(f"→ {out.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
