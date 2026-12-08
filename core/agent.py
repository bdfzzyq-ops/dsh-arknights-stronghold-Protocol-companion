"""托管入口：把「截图 → 局面 → 计划」串起来。

分工写死，别混：
- `core/vision.py`  只读像素（OCR），出结构化文字
- `core/policy.py`  只算，纯函数，不碰屏幕
- 本模块            粘合层：调 vision 拿局面，喂给 policy 出动作
- `core/flows.py`   执行动作（点屏幕）

**为什么要人给 round/money**：顶部状态栏的数字用 RapidOCR 读不稳
（实测「回合 6」只认得「回合」，资金数字一个都没认出来）。宁可让人给两个数，
也不猜一个错的数下去——猜错会买错卡、点空。

用法：
    python -m core.agent --sniff shots/s26.png
    python -m core.agent --plan --round 6 --money 9 --shot shots/s26.png \
        --bonds 坚守=10,谢拉格=10 --focus 坚守 --deployed 角峰,摆渡人,拜松
"""
from __future__ import annotations

import argparse
import json

from core import policy, vision


def _names(spec: str | None) -> list[dict]:
    """「角峰,拜松」→ [{"name": "角峰"}, {"name": "拜松"}]"""
    if not spec:
        return []
    return [{"name": n.strip()} for n in spec.replace("，", ",").split(",") if n.strip()]


def _bonds(spec: str | None) -> dict:
    """「坚守=10,谢拉格=10」→ {"坚守": 10, "谢拉格": 10}"""
    out = {}
    if not spec:
        return out
    for part in spec.replace("，", ",").split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            try:
                out[k.strip()] = int(v.strip())
            except ValueError:
                continue
    return out


def read_state(shot, *, round_no: int, money: int, deployed=(), bench=(),
               bonds=None, focus=None, second=None, band=None, fly=False) -> dict:
    """截图 + 人手补的数 → 局面 dict。

    `store` 里的卡：名字来自 OCR，cost 由 tier 推定（卡面价格数字读不出来），
    认不出的卡直接丢掉（不买不可知的卡）。
    """
    cards = vision.read_store(shot)
    store = []
    unknown = []
    for c in cards:
        if not c.get("name"):
            continue
        kind, rec = policy.classify_card(c["name"])
        if rec is None:
            unknown.append(c["name"])
            continue
        cost = rec.get("price") if kind == "equip" else policy.buy_price(rec["tier"])
        store.append({
            "idx": c["idx"],
            "name": rec["name"],
            "kind": kind,
            "tier": rec.get("tier"),
            "cost": int(cost or 3),
            "cost_estimated": True,
            "tags": c.get("tags") or [],
            "ocr_raw": c["name"],
        })
    return {
        "round": int(round_no),
        "money": int(money),
        "level": 0,
        "level_cost": None,
        "deployed": list(deployed),
        "bench": list(bench),
        "store": store,
        "bonds": dict(bonds or {}),
        "focus": focus,
        "second": second,
        "band": band,
        "fly": bool(fly),
        "_unknown_cards": unknown,
    }


def plan_from_state(state: dict) -> list[dict]:
    """局面 → 动作列表（policy.plan 的薄封装，留个地方放执行前的校验）。"""
    return policy.plan(state)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="agent", description="截图 → 局面 → 计划")
    ap.add_argument("--shot", required=True, help="1920x1080 的战场截图（商店展开态）")
    ap.add_argument("--sniff", action="store_true", help="只读不计划：打印识别到的卡")
    ap.add_argument("--plan", action="store_true", help="出计划")
    ap.add_argument("--round", type=int, help="第几回合（必填，OCR 读不准）")
    ap.add_argument("--money", type=int, help="当前资金（必填，OCR 读不准）")
    ap.add_argument("--deployed", help="场上干员名，逗号分隔")
    ap.add_argument("--bench", help="手牌干员名，逗号分隔")
    ap.add_argument("--bonds", help="盟约层数，如 坚守=10,谢拉格=10")
    ap.add_argument("--focus", help="主线盟约名")
    ap.add_argument("--second", help="副盟约名")
    ap.add_argument("--band", help="策略 id，如 band_amiya")
    ap.add_argument("--fly", action="store_true", help="本关有飞行敌人")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    a = ap.parse_args(argv)

    if a.sniff:
        cards = vision.read_store(a.shot)
        print(f"{a.shot}  识别到 {sum(1 for c in cards if c.get('name'))}/4 张卡")
        for c in cards:
            if not c.get("name"):
                print(f"  #{c['idx']} （空位/认不出）")
                continue
            kind, rec = policy.classify_card(c["name"])
            tag = {"unit": "干员", "equip": "装备", None: "认不出"}[kind]
            tier = f" {rec['tier']}阶" if rec and kind == "unit" else ""
            print(f"  #{c['idx']} {tag}{tier} {rec['name'] if rec else c['name']}"
                  f"  OCR={c['name']!r} conf={c.get('conf')} 标签={c.get('tags')}")
        return 0

    if not a.plan:
        ap.print_help()
        return 2
    if a.round is None or a.money is None:
        print("出计划必须给 --round 和 --money（OCR 读不准这两个数）")
        return 2

    st = read_state(a.shot, round_no=a.round, money=a.money,
                    deployed=_names(a.deployed), bench=_names(a.bench),
                    bonds=_bonds(a.bonds), focus=a.focus, second=a.second,
                    band=a.band, fly=a.fly)
    acts = plan_from_state(st)
    if a.json:
        print(json.dumps({"state": st, "acts": acts}, ensure_ascii=False, indent=1))
    else:
        print(f"回合 {st['round']}  资金 {st['money']}  商店 {len(st['store'])} 张")
        if st["_unknown_cards"]:
            print(f"  认不出（已跳过）：{st['_unknown_cards']}")
        for it in st["store"]:
            sc, why = policy.score_store_item(it, st)
            print(f"  #{it['idx']} {it['name']:10s} {it['cost']}费 ~{sc:6.2f}  " + " | ".join(why))
        print("计划：" + policy.summarize(acts))
        for x in acts:
            print("   ", json.dumps(x, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
