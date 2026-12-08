"""界面状态识别（P0-2）。

思路：**模板 = 从真截图里裁下来的小图**，在整帧上做归一化互相关（NCC）找最大值。
好处：
  - 不用标定任何坐标，模板自带形状/颜色特征；
  - 分辨率固定 1920x1080，不需要多尺度；
  - 模板可以在没有模拟器的时候用历史截图造（tools/make_templates.py）。

用法：
    from core.screens import detect, Screen
    st, score, where = detect(img)
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import numpy as np
from PIL import Image

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "assets" / "templates"
INDEX = TEMPLATE_DIR / "index.json"


class Screen(str, Enum):
    MAIN = "main"                  # 主界面
    LOBBY = "lobby"                # 卫戍协议大厅（个人模拟/联合模拟）
    DIFF = "diff"                  # 选规程（请选择模拟难度）
    PREP_COVENANT = "prep1"        # 1/3 确认本局信息（选盟约）
    PREP_STRATEGY = "prep2"        # 2/3 选择策略
    PREP_TEAM = "prep3"            # 3/3 确定自选编队
    BATTLE_REST = "rest"           # 回合·休整（可买可放）
    BATTLE_FIGHT = "fight"         # 回合·战斗
    SETTLE = "settle"              # 结算
    DIALOG = "dialog"              # 任意黑底确认弹窗
    LOGIN = "login"                # 登录页（开始唤醒）
    POPUP = "popup"                # 今日配给等常见弹窗
    UNKNOWN = "unknown"


# 每个状态的阈值：低于它就认为不是这个状态
THRESHOLDS = {
    Screen.MAIN: 0.72,
    Screen.LOBBY: 0.72,
    Screen.DIFF: 0.72,
    Screen.PREP_COVENANT: 0.72,
    Screen.PREP_STRATEGY: 0.72,
    Screen.PREP_TEAM: 0.72,
    Screen.BATTLE_REST: 0.72,
    Screen.BATTLE_FIGHT: 0.72,
    Screen.SETTLE: 0.72,
    Screen.DIALOG: 0.80,   # 弹窗必须先挡住，阈值高一点
}


def gray(a: np.ndarray) -> np.ndarray:
    return a[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)


def _box_sums(a: np.ndarray, th: int, tw: int) -> tuple[np.ndarray, np.ndarray]:
    """每个 (th,tw) 窗口的 元素和 / 平方和（valid 区域），用积分图算，O(N)。"""
    c1 = np.cumsum(np.cumsum(a, axis=0), axis=1)
    c2 = np.cumsum(np.cumsum(a * a, axis=0), axis=1)
    c1 = np.pad(c1, ((1, 0), (1, 0)))
    c2 = np.pad(c2, ((1, 0), (1, 0)))
    s1 = c1[th:, tw:] - c1[:-th, tw:] - c1[th:, :-tw] + c1[:-th, :-tw]
    s2 = c2[th:, tw:] - c2[:-th, tw:] - c2[th:, :-tw] + c2[:-th, :-tw]
    return s1, s2


def ncc_map(frame_g: np.ndarray, tpl_g: np.ndarray) -> np.ndarray:
    """归一化互相关的整张得分图（形状 = valid 区域），FFT 实现。"""
    fh, fw = frame_g.shape
    th, tw = tpl_g.shape
    if th > fh or tw > fw:
        return np.zeros((1, 1), np.float32)
    n = th * tw
    t = tpl_g.astype(np.float64)
    t_mean = t.mean()
    t_var = float(((t - t_mean) ** 2).sum())
    if t_var <= 1e-9:
        return np.zeros((fh - th + 1, fw - tw + 1), np.float32)

    # 线性互相关
    shape = (fh + th - 1, fw + tw - 1)
    F = np.fft.rfft2(frame_g, shape)
    G = np.fft.rfft2(t[::-1, ::-1], shape)
    corr = np.fft.irfft2(F * G, shape)[th - 1:fh, tw - 1:fw]

    # 用双精度积分图算窗口均值/方差（_box_sums 曾在某些帧给出 >1 的分，弃用）
    f = frame_g.astype(np.float64)
    ii = np.zeros((fh + 1, fw + 1), np.float64)
    ii[1:, 1:] = f.cumsum(0).cumsum(1)
    ii2 = np.zeros((fh + 1, fw + 1), np.float64)
    ii2[1:, 1:] = (f * f).cumsum(0).cumsum(1)

    def win(ii_):
        return (ii_[th:, tw:] - ii_[:-th, tw:] - ii_[th:, :-tw] + ii_[:-th, :-tw])

    s1, s2 = win(ii), win(ii2)
    mu = s1 / n
    var = np.maximum(s2 - n * mu * mu, 1e-6)
    score = (corr - n * mu * t_mean) / (np.sqrt(var) * np.sqrt(t_var) + 1e-9)
    score = np.clip(score, -1.0, 1.0)
    return score.astype(np.float32)


def ncc(frame_g: np.ndarray, tpl_g: np.ndarray) -> tuple[float, tuple[int, int]]:
    """最高 NCC 与左上角坐标。"""
    m = ncc_map(frame_g, tpl_g)
    if m.size == 0:
        return -1.0, (0, 0)
    i = int(np.argmax(m))
    y, x = divmod(i, m.shape[1])
    return float(m[y, x]), (int(x), int(y))


@dataclass
class Template:
    screen: Screen
    path: Path
    arr: np.ndarray


class Matcher:
    def __init__(self, index: Path = INDEX) -> None:
        self.items: list[Template] = []
        if not index.exists():
            return
        data = json.loads(index.read_text(encoding="utf-8"))
        for e in data.get("templates", []):
            p = TEMPLATE_DIR / e["file"]
            if not p.exists():
                continue
            a = np.asarray(Image.open(p).convert("RGB"))
            self.items.append(Template(Screen(e["screen"]), p, gray(a)))

    

# ---- 商店条（收起/展开）状态 ----
SHOP_BTN = (1877, 1012)          # 收起/展开 按钮中心（全分辨率，点击用）
SHOP_BOX = (1690, 975, 1920, 1070)   # 按钮整块 230×95，模板就是按这块截的
_shop_tpl = {}

def _shop_templates():
    if _shop_tpl:
        return _shop_tpl
    import json
    idx = json.loads((TEMPLATE_DIR / "index.json").read_text(encoding="utf-8"))
    for name in ("shop_open", "shop_closed"):
        path = TEMPLATE_DIR / f"{name}.png"
        if path.exists():
            _shop_tpl[name] = np.asarray(Image.open(path).convert("L"), dtype=np.float64)
    return _shop_tpl

def _shop_state_band(img):
    """兜底判据：商店展开时屏幕中下部整条被卡片带盖住（暗），收起时是亮地图。

    实测（AC-SP-1 休整期）：展开 band 暗像素占比 0.513，收起 0.169。
    模板失配常见的场合是开局弹窗半透明压暗全屏，此时这里也会判成 open——
    多按一次「收起」是无害的，所以宁可给结论也不要返回 None。
    """
    a = np.asarray(img, dtype=np.float64)
    g = a.mean(axis=2) if a.ndim == 3 else a
    h = g.shape[0]
    band = g[int(h * 0.66):int(h * 0.84)]
    if band.size == 0:
        return None
    frac = float((band < 95).mean())
    if frac >= 0.40:
        return "open"
    if frac <= 0.25:
        return "closed"
    return None


def shop_state(img):
    """返回 'open' / 'closed' / None（拿不准）。先按按钮区模板分，失配再按卡片带兜底。

    img 允许是 int16 / float（battle.load 返回的就是 int16），这里统一转 uint8 再比模板：
    Image.fromarray 吃不下 (H,W,3) 的 int16。
    """
    img = np.asarray(img)
    if img.dtype != np.uint8:
        img = img.astype(np.uint8)
    tpls = _shop_templates()
    if not tpls:
        return None
    x0, y0, x1, y1 = SHOP_BOX
    win = np.asarray(Image.fromarray(img).convert("L"), dtype=np.float64)[y0:y1, x0:x1]
    best, name = -1.0, None
    for k, t in tpls.items():
        if t.shape != win.shape:
            continue
        sc = float(ncc(win, t)[0])
        if sc > best:
            best, name = sc, k
    if best < 0.8:
        return None
    return "open" if name == "shop_open" else "closed"

def _detect(self, img: np.ndarray, step: int = 4):
        """返回 (state, score, xy, 明细)。弹窗优先；无命中则 UNKNOWN。"""
        g = gray(img)
        detail: dict[str, float] = {}
        best: dict[Screen, tuple[float, tuple[int, int]]] = {}
        for t in self.items:
            sc, xy = ncc(g, t.arr)
            detail[f"{t.screen.value}:{t.path.name}"] = round(sc, 3)
            if t.screen not in best or sc > best[t.screen][0]:
                best[t.screen] = (sc, xy)
        if not best:
            return Screen.UNKNOWN, -1.0, (0, 0), detail
        if Screen.DIALOG in best and best[Screen.DIALOG][0] >= THRESHOLDS[Screen.DIALOG]:
            sc, xy = best[Screen.DIALOG]
            return Screen.DIALOG, sc, xy, detail
        passed = [(s, sc, xy) for s, (sc, xy) in best.items()
                  if sc >= THRESHOLDS.get(s, 0.72)]
        if passed:
            sc, (s, xy) = max((v[0], (k, v[1])) for k, v in best.items()
                              if v[0] >= THRESHOLDS.get(k, 0.72))
            return s, sc, xy, detail
        top = max(best.items(), key=lambda kv: kv[1][0])
        return Screen.UNKNOWN, top[1][0], top[1][1], detail


Matcher.detect = _detect


_DEFAULT: Matcher | None = None


def matcher() -> Matcher:
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = Matcher()
    return _DEFAULT


def detect(img: np.ndarray, step: int = 4):
    return matcher().detect(img, step=step)


if __name__ == "__main__":
    import sys as _sys
    if len(_sys.argv) > 1:
        _img = np.asarray(Image.open(_sys.argv[1]).convert("RGB"))
        _st, _sc, _xy, _d = detect(_img)
        print(f"{_st.value}  score={_sc:.3f}  xy={_xy}")
        for _k, _v in sorted(_d.items(), key=lambda kv: -kv[1])[:6]:
            print(f"   {_k}  {_v}")
