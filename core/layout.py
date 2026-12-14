"""布阵（放置位置）求解 —— 路线感知版。

数据链：
1. `assets/data/routes.json` 来自 Stronghold-Protocol 的
   `data/versions/act3autochess-v3_1_1/stages.json`，含每张图：
   - `deployTiles.normal.melee`：可站人的逻辑格 `[row, col]`
   - `groundPaths`：敌人行进路线，值是 `[row, col]` 折线点（含拐弯点）
2. 逻辑格 ↔ 屏幕格（我们点坐标用的 (k, j)）的映射**是实测拟合出来的**：
       row = j + 6 ,  col = k - 1
   验证：`deployTiles.melee` 与 `battle.ground_pool()` 的 13 个格子 **13/13 全部命中**。

于是「这个格子卡不卡路」「这个格子能覆盖几格路」都能算，不再靠猜。

评分（结构照 `bot.js::planLayoutSteps`，打分换成本仓数据）：
    value(k,j) = 卡路分 + 覆盖分
      卡路分：该格本身在路上 → +30（阻挡位卡在必经之路最值钱）
      覆盖分：3 格切比雪夫半径内落在路线上的格数 × 6
      贴路分：到最近路线点的曼哈顿距离 ≤2 → +8（远程站路边，近战站路中）
      医疗位：能覆盖到已占格（己方）→ ×2 加权

对外：
    plan_placement(n, occupied, ground, stage="act3autochess_m01") -> [(k, j)]
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Set, Tuple

Cell = Tuple[int, int]
ROUTES = Path(__file__).resolve().parent.parent / "assets" / "data" / "routes.json"
ROWS_OFFSET = 6      # row = j + 6
COLS_OFFSET = -1     # col = k - 1

_cache: Dict[str, dict] | None = None


def routes(stage: str = "act3autochess_m01") -> dict:
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(ROUTES.read_text(encoding="utf-8"))
        except Exception:
            _cache = {}
    return _cache.get(stage) or {}


def to_logic(cell: Cell) -> Cell:
    """屏幕格 (k,j) → 逻辑 [row,col]。"""
    return (cell[1] + ROWS_OFFSET, cell[0] + COLS_OFFSET)


def to_screen(logic: Cell) -> Cell:
    """逻辑 [row,col] → 屏幕格 (k,j)。"""
    return (logic[1] - COLS_OFFSET, logic[0] - ROWS_OFFSET)


def path_cells(stage: str = "act3autochess_m01") -> Set[Cell]:
    """所有路线上被踩过的逻辑格（去重）。"""
    out: Set[Cell] = set()
    for pts in (routes(stage).get("groundPaths") or {}).values():
        for pt in pts:
            out.add((int(pt[0]), int(pt[1])))
    return out


def _near(path: Set[Cell], cell: Cell, r: int = 1) -> bool:
    row, col = cell
    for dr in range(-r, r + 1):
        for dc in range(-r, r + 1):
            if (row + dr, col + dc) in path:
                return True
    return False


def _cover_score(path: Set[Cell], cell: Cell, radius: int = 2) -> int:
    """站在 cell 能覆盖多少「路线格」（切比雪夫半径近似攻击范围）。"""
    row, col = cell
    n = 0
    for dr in range(-radius, radius + 1):
        for dc in range(-radius, radius + 1):
            if (row + dr, col + dc) in path:
                n += 1
    return n


BOSS_SIDE_J = None      # boss 关把分数往 boss 来的一侧压；由 flows 按当前回合设置


def score_cell(k: int, j: int, stage: str = "act3autochess_m01",
               occupied: Iterable[Cell] = (), melee: bool = True) -> int:
    path = path_cells(stage)
    if not path:
        return 0
    lg = to_logic((k, j))
    v = _cover_score(path, lg) * 6
    if lg in path:
        v += 30 if melee else 6
    if _near(path, lg, 1):
        v += 8
    if melee and not _near(path, lg, 2):
        v -= 12          # 近战离路太远等于白站
    if BOSS_SIDE_J is not None and j >= BOSS_SIDE_J:
        v += 14          # boss 关：boss 从这一侧进场，火力先压这边
    # 医疗/远程：贴近己方
    occ = {to_logic(c) for c in occupied}
    if occ:
        near_ally = sum(1 for a in occ if max(abs(a[0] - lg[0]), abs(a[1] - lg[1])) <= 2)
        if not melee:
            v += near_ally * 4
    return v


def plan_placement(
    n: int,
    occupied: Iterable[Cell] = (),
    ground: Sequence[Cell] = (),
    stage: str = "act3autochess_m01",
    melee_first: bool = True,
) -> List[Cell]:
    """返回 n 个优先级从高到低的候选格。

    顺序 = 先按「近战视角」打分排一遍（卡路优先），再按「远程视角」补。
    这样前几个人落在路口，后面的人落在能看见路的位置。
    """
    if n <= 0:
        return []
    taken: Set[Cell] = set(tuple(c) for c in occupied)
    cand = [tuple(g) for g in ground if tuple(g) not in taken]
    if not cand:
        return []
    occ = list(taken)
    v_melee = {c: score_cell(c[0], c[1], stage, occ, melee=True) for c in cand}
    v_range = {c: score_cell(c[0], c[1], stage, occ, melee=False) for c in cand}

    out: List[Cell] = []
    pool = list(cand)
    for i in range(min(n, len(pool))):
        table = v_melee if (i < 2 and melee_first) else v_range
        best = max(pool, key=lambda c: (table[c], -c[0], -c[1]))
        pool.remove(best)
        out.append(best)
        occ.append(best)
        # 占位后重新打分（覆盖会变）
        for c in pool:
            v_range[c] = score_cell(c[0], c[1], stage, occ, melee=False)
            v_melee[c] = score_cell(c[0], c[1], stage, occ, melee=True)
    return out

def deploy_cells(stage: str = "act3autochess_m01", mode: str = "normal"):
    """地图**静态**部署格（用户口径：每张图可放/不可放基本不变，只有 boss 关会变）。

    返回 (melee_screen, ranged_screen, changed_screen)：
        melee_screen  可站地面格，屏幕坐标 (k, j)
        ranged_screen 仅远程可站（高台），普通关为空，bossLeft/bossRight 才有
        changed_screen 被装置改变性质的格（本仓暂当不可放）
    """
    dt = routes(stage).get("deployTiles") or {}
    m = dt.get(mode) or dt.get("normal") or {}
    def conv(items):
        out = []
        for it in (items or []):
            try:
                out.append(to_screen((int(it[0]), int(it[1]))))
            except Exception:
                continue
        return out
    return (conv(m.get("melee")), conv(m.get("rangedOnly")), conv(m.get("changedByDevices")))


def boss_mode(round_no: int | None) -> str:
    """Boss 关判定：14 回合是 boss 场（`User said (m01962 区)`：14 回合打 boss）。"""
    return "bossLeft" if (round_no or 0) >= 14 else "normal"
