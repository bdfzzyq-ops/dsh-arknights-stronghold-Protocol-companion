"""格子层：把「战场第 c 列第 r 行」换算成屏幕坐标。

明日方舟的战场是斜 45° 菱形网格，所以不能按矩形网格算。
做法：标定四个角（左/上/右/下），然后用双线性插值 —— 四个角准了，中间的格子自然准。

只标 4 个点 vs 标 40 个点：4 个点错一次全是错的，40 个点能发现偏差。
所以 CALIBRATION.md 要求先标 4 角，再用中间格子验证 2 个点，偏差 > 8px 就重新标。
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CALIB_PATH = ROOT / "core" / "calib.json"


def load(path: str | Path | None = None) -> dict:
    p = Path(path) if path else CALIB_PATH
    return json.loads(p.read_text(encoding="utf-8"))


def save(calib: dict, path: str | Path | None = None) -> Path:
    p = Path(path) if path else CALIB_PATH
    p.write_text(json.dumps(calib, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def tile_center(calib: dict, col: float, row: float) -> tuple[int, int]:
    """(col,row) 支持小数，比如 (3.5, 2) 是第 3、4 列之间。

    标定语义：field.corners 记的是**四个最外格的中心**，即
      left  = (0, 0)            top    = (cols-1, 0)
      bottom= (0, rows-1)       right  = (cols-1, rows-1)
    因此 col 归一化用 col/(cols-1)，不要用 (col+0.5)/cols。
    """
    f = calib.get("field") or {}
    corners = f.get("corners") or {}
    if any(corners.get(k) is None for k in ("left", "top", "right", "bottom")):
        raise ValueError("战场四角没标定（field.corners.left/top/right/bottom），见 docs/CALIBRATION.md")
    if not f.get("cols") or not f.get("rows"):
        raise ValueError("战场格数没填（field.cols / field.rows）")
    L = np.array(corners["left"], dtype=float)
    T = np.array(corners["top"], dtype=float)
    R = np.array(corners["right"], dtype=float)
    B = np.array(corners["bottom"], dtype=float)
    cols, rows = float(f["cols"]), float(f["rows"])
    u = col / (cols - 1) if cols > 1 else 0.0
    v = row / (rows - 1) if rows > 1 else 0.0
    u = min(max(u, 0.0), 1.0)
    v = min(max(v, 0.0), 1.0)
    p = (1 - u) * (1 - v) * L + u * (1 - v) * T + (1 - u) * v * B + u * v * R
    return int(round(p[0])), int(round(p[1]))


def resolve_xy(calib: dict, dotted: str):
    """'screens.room.准备' -> (x, y)；找不到或不是点返回 None。"""
    node = calib
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    if (
        isinstance(node, (list, tuple))
        and len(node) == 2
        and all(isinstance(v, (int, float)) for v in node)
    ):
        return int(node[0]), int(node[1])
    return None


def check(calib: dict) -> list[str]:
    """返回缺失字段清单，空列表表示可战斗。"""
    need = []
    f = calib.get("field") or {}
    corners = f.get("corners") or {}
    for k in ("left", "top", "right", "bottom"):
        if not corners.get(k):
            need.append(f"field.corners.{k}")
    if not f.get("cols"):
        need.append("field.cols")
    if not f.get("rows"):
        need.append("field.rows")
    if not (calib.get("shop") or {}).get("slots"):
        need.append("shop.slots")
    if not (calib.get("operator_bar") or {}).get("cards"):
        need.append("operator_bar.cards")
    if not (calib.get("facing") or {}).get("right"):
        need.append("facing.right")
    for path in ("screens.room.准备", "screens.room.加入"):
        node = calib
        for part in path.split("."):
            node = (node or {}).get(part) if isinstance(node, dict) else None
        if not node:
            need.append(path)
    return need
