"""界面识别：给一张截图，回答"现在是什么界面"。

模板放在 assets/templates/ 下，文件名（去扩展名）就是界面名，例如：
  assets/templates/battle.png     -> "battle"
  assets/templates/shop.png       -> "shop"
  assets/templates/room-ready.png -> "room-ready"

模板怎么来：正常玩到那个界面 → `python core/cli.py shot --out shots/x.png` →
用任意看图工具裁出**稳定不变的一小块**（按钮、标题、角标，别裁会动的文字数字）→
存成 assets/templates/<名字>.png。裁得越小越快，64x64 ~ 200x200 最合适。
"""

from __future__ import annotations

from pathlib import Path

from core import vision

ROOT = Path(__file__).resolve().parents[1]
TPL_DIR = ROOT / "assets" / "templates"


def list_templates(tpl_dir: Path | None = None) -> list[Path]:
    d = Path(tpl_dir or TPL_DIR)
    if not d.exists():
        return []
    return sorted(p for p in d.glob("*.png") if p.is_file())


def detect(device, threshold: float = 0.85, tpl_dir: Path | None = None) -> dict:
    """返回 {'best': 名字或None, 'hits': [{name, score, xy}]}。"""
    tpls = list_templates(tpl_dir)
    if not tpls:
        return {"best": None, "hits": [], "note": "还没有模板，见 core/screens.py 顶部说明"}
    screen, meta = device.capture_rgb()
    hits = []
    for p in tpls:
        tpl = vision.load_rgb(p)
        found = vision.match(screen, tpl, threshold)
        top = max(found, key=lambda h: h["score"]) if found else {"score": 0.0, "x": -1, "y": -1, "w": 0, "h": 0}
        hits.append(
            {
                "name": p.stem,
                "score": round(float(top["score"]), 3),
                "xy": vision.center(top) if found else None,
            }
        )
    hits.sort(key=lambda h: h["score"], reverse=True)
    best = hits[0]["name"] if hits and hits[0]["score"] >= threshold else None
    return {"best": best, "hits": hits, "capture_ms": round(meta["ms"], 1)}
