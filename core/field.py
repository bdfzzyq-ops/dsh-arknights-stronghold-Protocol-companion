"""战场模型 —— 照 bot.js::fieldModel / traceLine / rangeTiles / effDps / armorFit 移植。

bot.js 里这一组函数解决三件事：
  1. 这一回合的敌人**从哪条路走**（routes → 格子集合）；
  2. 一个站位**覆盖**几条路、离路多远（决定"站对了没有"）；
  3. 这个干员打这些敌人**有效 DPS 多少**（攻速 × 攻击 × 护甲/法抗折算）。

我们没有内存对象，数据来自 `assets/data/`：
  * `waves.json[stage].routes`：`{"motion": "WALK", "start": [row,col], "end": [row,col], "checkpoints": [...]}`
  * `enemies.json[..].stats`：max_hp / atk / def / res
  * `units.json[..]`：attack_kind / dmg_type / stats.atk / range_grid / can_hit_fly
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "assets" / "data"

STAGE_DEFAULT = "act3autochess_01"   # waves.json 里没有 *_m01，第一关就是 _01


@lru_cache(maxsize=4)
def _json(name: str) -> dict:
    p = DATA / f"{name}.json"
    if not p.exists():
        return {}
    raw = json.loads(p.read_text(encoding="utf-8"))
    return list(raw.values()) if isinstance(raw, list) else raw


@lru_cache(maxsize=4)
def waves() -> dict:
    return _json("waves")


@lru_cache(maxsize=4)
def enemies() -> dict:
    return _json("enemies")


@lru_cache(maxsize=4)
def units() -> dict:
    return _json("units")


# ---------------------------------------------------------------- 路线

def trace_line(points: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """bot.js::traceLine —— 折线取整格（不含重复点）。"""
    out: list[tuple[int, int]] = []
    for i in range(len(points) - 1):
        r0, c0 = points[i]
        r1, c1 = points[i + 1]
        n = max(1, abs(r1 - r0), abs(c1 - c0))
        for k in range(n + 1):
            t = (round(r0 + (r1 - r0) * k / n), round(c0 + (c1 - c0) * k / n))
            if not out or out[-1] != t:
                out.append(t)
    return out


def stage_waves(stage: str = STAGE_DEFAULT) -> dict:
    t = waves()
    if stage in t:
        return t[stage]
    # 按前缀猜：m01 之类
    for k, v in t.items():
        if k.endswith(stage) or stage in k:
            return v
    return next(iter(t.values())) if t else {}


def routes(stage: str = STAGE_DEFAULT) -> list[list[tuple[int, int]]]:
    """每一条出怪路线展开成格子序列（row, col），坐标是**服务端口径**。"""
    w = stage_waves(stage)
    out = []
    for r in w.get("routes") or []:
        pts = []
        if r.get("start"):
            pts.append(tuple(r["start"]))
        for cp in r.get("checkpoints") or []:
            pts.append(tuple(cp))
        if r.get("end"):
            pts.append(tuple(r["end"]))
        if len(pts) >= 2:
            out.append(trace_line(pts))
    return out


@lru_cache(maxsize=8)
def route_tiles(stage: str = STAGE_DEFAULT) -> frozenset[tuple[int, int]]:
    s: set[tuple[int, int]] = set()
    for line in routes(stage):
        s.update(line)
    return frozenset(s)


def _cheb(a: tuple[int, int], b: tuple[int, int]) -> int:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def coverage(cell: tuple[int, int], radius: int = 2,
             stage: str = STAGE_DEFAULT) -> int:
    """这个格子（服务端口径）在半径内能碰到多少条**不同的**路线。"""
    n = 0
    for line in routes(stage):
        if any(_cheb(cell, t) <= radius for t in line):
            n += 1
    return n


def on_route(cell: tuple[int, int], stage: str = STAGE_DEFAULT) -> bool:
    return cell in route_tiles(stage)


# ---------------------------------------------------------------- 数值

_BY_NAME: dict | None = None


def by_name(name: str | None) -> dict | None:
    """units.json 的键是 id，界面上只有中文名，这里建一次名字索引。"""
    global _BY_NAME
    if _BY_NAME is None:
        _BY_NAME = {str(v.get("name") or ""): v for v in units().values() if v.get("name")}
    return _BY_NAME.get(str(name or ""))


def unit_stats(unit: dict | None) -> dict:
    if not unit:
        return {"max_hp": 2000, "atk": 500, "def": 200, "res": 10, "block_cnt": 1}
    if not unit.get("stats") and unit.get("name"):
        unit = by_name(unit.get("name")) or unit     # 界面只给中文名，表按 id 存
    return unit.get("stats") or {}


def eff_dps(unit: dict | None, enemy_def: float = 200.0, enemy_res: float = 20.0) -> float:
    """bot.js::effDps 的简化版：物理按 def 折算，法术按 res 百分比折算。

    真实攻速要从 garrison 表拿 interval；没有就按每秒 1 次算，只用于**相对比较**。
    """
    st = unit_stats(unit)
    atk = float(st.get("atk") or 0)
    kind = (unit or {}).get("attack_kind") or "melee"
    dmg = (unit or {}).get("dmg_type") or "phys"
    if kind == "none" or atk <= 0:
        return 0.0
    if dmg == "arts":
        mult = max(0.05, 1.0 - enemy_res / 100.0)
    else:
        mult = max(atk * 0.05, atk - enemy_def) / atk if atk else 0.0
    return atk * mult


def armor_fit(unit: dict | None, enemy_def: float = 200.0, enemy_res: float = 20.0) -> float:
    """0~1：这个干员对当前敌人护甲的适配度（物理高攻 vs 低防 → 1）。"""
    st = unit_stats(unit)
    atk = float(st.get("atk") or 1)
    dmg = (unit or {}).get("dmg_type") or "phys"
    if dmg == "arts":
        return max(0.0, min(1.0, 1.0 - enemy_res / 100.0))
    return max(0.0, min(1.0, (atk - enemy_def) / max(atk, 1.0) + 0.2))


def round_threat(round_no: int, boss: bool = False) -> tuple[float, float]:
    """这一回合敌人的（平均防御, 平均法抗）——没有波次配表就按回合线性抬。"""
    if boss:
        return 600.0, 40.0
    return 120.0 + 30.0 * max(0, int(round_no) - 1), 15.0 + 2.0 * max(0, int(round_no) - 1)


def summarize(stage: str = STAGE_DEFAULT) -> str:
    rs = routes(stage)
    tiles = route_tiles(stage)
    return f"{stage}: {len(rs)} 条路线，{len(tiles)} 个格子"
