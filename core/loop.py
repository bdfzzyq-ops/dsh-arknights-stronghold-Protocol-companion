"""最小状态机驱动：看屏幕 → 认状态 → 走一步。P0-3/P0-4 的地基。

设计原则（写死的约定，别改成"聪明版"）：
1. 每一轮都重新截图识别，不缓存状态；识别不到就停，不猜。
2. 黑底确认弹窗、今日配给弹窗、登录页属于"打断"，必须先清掉再继续。
3. 只做"进入对局到 rest（回合·休整）"这一段；战斗/换位由 battle.py 负责。
4. 每一步都是幂等的：重复执行不会把局面搞坏（点错最多停在原地）。

用法：
    python core/loop.py --dry          # 只打印识别结果与下一步，不点
    python core/loop.py --to rest      # 走到 rest 为止
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.device import Device
from core.screens import Screen, detect

# 清理类动作用的坐标（全分辨率 1920x1080）
BTN = {
    "popup_ok": (964, 953),     # 今日配给 ✓
    "dialog_cancel": (480, 720),  # 黑底弹窗 取消
    "login_start": (958, 766),  # 开始唤醒
    "main_terminal": (1450, 280),  # 首页 终端
    "lobby_solo_tab": (1400, 833),  # 个人模拟
    "lobby_independent": (1720, 960),  # 独立模拟
    "diff_start": (1672, 1007),  # 开始模拟
    "prep_ready": (1665, 973),  # 准备就绪（各准备页通用）
    "prep_confirm": (1600, 965),  # 选策略页 确认选择
    "rest_ready": (1665, 180),  # 休整页 准备就绪 → 进战斗
}

# 状态 → 动作名；None 表示"到此为止"
NEXT: dict[Screen, str | None] = {
    Screen.LOGIN: "login_start",
    Screen.POPUP: "popup_ok",
    Screen.DIALOG: "dialog_cancel",
    Screen.MAIN: "main_terminal",
    Screen.LOBBY: "lobby_solo_tab",
    Screen.DIFF: "diff_start",
    Screen.PREP_COVENANT: "prep_ready",
    Screen.PREP_STRATEGY: "prep_confirm",
    Screen.PREP_TEAM: "prep_ready",
    Screen.BATTLE_REST: "rest_ready",
}


def snap(dev: Device, path: str = "shots/_loop.png") -> np.ndarray:
    png = dev.capture_png(path)
    return np.asarray(Image.open(png).convert("RGB"))


def step(dev: Device, dry: bool = False) -> str:
    img = snap(dev)
    st, sc, xy, _ = detect(img)
    act = NEXT.get(st)
    if act is None:
        print(f"  {st.value:8s} score={sc:.3f} → 无既定动作，停")
        return "stop"
    x, y = BTN[act]
    print(f"  {st.value:8s} score={sc:.3f} → {act}({x},{y})")
    if not dry:
        dev.tap(x, y)
    return act


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--to", default="rest",
                    help="走到哪个状态为止：lobby/diff/prep1/prep2/prep3/rest")
    ap.add_argument("--max-steps", type=int, default=25)
    args = ap.parse_args()

    stop_at = {"rest": Screen.BATTLE_REST, "lobby": Screen.LOBBY,
               "diff": Screen.DIFF, "prep1": Screen.PREP_COVENANT,
               "prep2": Screen.PREP_STRATEGY, "prep3": Screen.PREP_TEAM}[args.to]

    dev = Device()
    for i in range(args.max_steps):
        img = snap(dev)
        st, sc, xy, detail = detect(img)
        print(f"[{i}] {st.value:8s} score={sc:.3f}")
        if st == stop_at:
            print("到达目标状态，停")
            return 0
        if st == Screen.BATTLE_REST and stop_at == Screen.BATTLE_REST:
            return 0
        act = NEXT.get(st)
        if act is None or st == Screen.BATTLE_FIGHT or st == Screen.SETTLE:
            print(f"  卡在 {st.value}（top: {max(detail.items(), key=lambda kv: kv[1])}）")
            return 2
        x, y = BTN[act]
        if args.dry:
            print(f"  [dry] 会点 {act}({x},{y})")
            return 0
        dev.tap(x, y)
        time.sleep(1.6)
    print("步数用尽")
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
