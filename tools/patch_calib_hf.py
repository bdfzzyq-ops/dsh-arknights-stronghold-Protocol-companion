# -*- coding: utf-8 -*-
"""把卫戍协议（hf）流程用到的固定按钮一次性写进 core/calib.json。

幂等：已存在的键不覆盖（除非 --force），标定值只从这里改，代码里不写裸像素。

用法：
    python tools/patch_calib_hf.py           # 只补缺失的键
    python tools/patch_calib_hf.py --force   # 全部按下面这张表覆盖
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CALIB = ROOT / "core" / "calib.json"

# 全部按 1920x1080、模拟器 1:1 标定。来源：2026-12-08 AC-SP-1 规程1 实跑。
HF = {
    # ---- 大厅 ----
    "solo_entry": [1625, 950],          # 「独立模拟」（单人开一局）
    "quick_entry": [1225, 950],         # 「极速模拟」
    "invite_entry": [1037, 945],        # 「模拟邀约」
    "theme_entry": [472, 945],          # 「更换主题」
    "diff_list_down": [1822, 67],       # 难度列表右上「↑↓」的下箭头
    "diff_list_up": [1822, 22],
    "diff_start": [1717, 950],          # 难度页「开始模拟」
    # ---- 开局三步确认 ----
    "prep_ready": [1560, 955],          # 1/3 页「准备就绪」——点文字中心，右侧小图标是退出
    "prep_cards": [[1067, 375], [1267, 375], [1467, 375], [1667, 375]],   # 2/3 策略卡第一排
    "prep_confirm": [1620, 920],        # 2/3 页「确认选择」（实测点不动，兜底等倒计时）
    # ---- 战场 ----
    "battle_ready": [1738, 170],        # 右上「准备就绪」
    "battle_ready_confirm": [1288, 733],  # 二次确认
    "shop_toggle": [1700, 945],         # 右下「≪展开 / ≫收起」
    "shop_cards": [[776, 888], [995, 888], [1282, 888], [1512, 888]],     # 四张卡的点击位（双击买）
    "sell_button": [958, 392],          # 选中干员后「出售」
    "enemy_info": [1418, 48],           # 敌人详情
    "level_up": [400, 812],
    # 拖拽中途放弃：白菱形框左上角那个红「点击取消」（实测 758,158）
    "grab_cancel": [758, 158],             # 左下「升级」
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    doc = json.loads(CALIB.read_text(encoding="utf-8"))
    hf = doc.setdefault("screens", {}).setdefault("hf", {})
    added, kept = [], []
    for k, v in HF.items():
        if k in hf and not args.force:
            kept.append(k)
            continue
        hf[k] = v
        added.append(k)
    CALIB.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                     encoding="utf-8")
    print(f"写入 {len(added)} 项：{added}")
    print(f"保留 {len(kept)} 项：{kept}")
    print(f"落盘 {CALIB}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
