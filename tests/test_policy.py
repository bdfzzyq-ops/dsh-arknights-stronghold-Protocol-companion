"""core/policy.py 的单测。全部是纯函数，不需要模拟器。

跑法：
    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import policy as P  # noqa: E402


def base_state(**over):
    st = {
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
    st.update(over)
    return st


class TestPriors(unittest.TestCase):
    def test_income_matches_official_table(self):
        # config.json economy.income = [0,4,5,6,7,8,9,10,11,11,...]，公式 min(3+round, 11)
        # 实测吻合：回合1=4 / 回合3=6 / 回合4=7；上限是 11 不是 12（第9回合起封顶）
        self.assertEqual(P.income_of(1), 4)
        self.assertEqual(P.income_of(3), 6)
        self.assertEqual(P.income_of(4), 7)
        self.assertEqual(P.income_of(9), 11)
        self.assertEqual(P.income_of(12), 11)
        self.assertEqual(P.income_of(99), 11, "超过表长要封顶，不能越界")

    def test_band_strength_only_abyss(self):
        self.assertEqual(P.band_strength("band_amiya", "normal"), 1.0)
        self.assertEqual(P.band_strength("band_clementia", "normal"), 1.0)

    def test_band_strength_orders_like_the_table(self):
        top = P.band_strength("band_amiya", "abyss")
        mid = P.band_strength("band_sciurus", "abyss")
        bottom = P.band_strength("band_clementia", "abyss")
        self.assertGreater(top, mid)
        self.assertGreater(mid, bottom)
        self.assertLess(bottom, 0.05, "六次方要把垫底的压到很低")

    def test_unknown_band_falls_back_to_mean(self):
        self.assertEqual(P.band_strength("band_does_not_exist", "abyss"),
                         P.band_strength(None, "abyss"))

    def test_lp_weight_monotonic(self):
        self.assertEqual(P.lp_weight(18), 1.0, "18 点以下不额外加权")
        self.assertGreater(P.lp_weight(20), P.lp_weight(19))


class TestScore(unittest.TestCase):
    def test_cannot_afford(self):
        st = base_state(money=1)
        sc, why = P.score_store_item({"idx": 0, "name": "x", "cost": 3}, st)
        self.assertEqual(sc, P.P_CANT_AFFORD)
        self.assertIn("买不起", why[0])

    def test_same_name_gets_bonus(self):
        st = base_state(money=99)
        sc_a, _ = P.score_store_item({"idx": 0, "name": "角峰", "cost": 2}, st)
        sc_b, _ = P.score_store_item({"idx": 1, "name": "陌生人", "cost": 2}, st)
        self.assertGreater(sc_a, sc_b, "同名能合并/叠层，应该分更高")

    def test_thin_bond_gets_bonus(self):
        """精准 0 层时，精准成员要比认不出的干员分高（认不出恒 0）。"""
        st = base_state(money=99, bonds={"坚守": 10, "精准": 0})
        st["focus"] = "坚守"
        sc_a, why = P.score_store_item({"idx": 0, "name": "灰喉", "cost": 2}, st)
        sc_b, _ = P.score_store_item({"idx": 1, "name": "路人甲", "cost": 2}, st)
        self.assertGreater(sc_a, sc_b, "精准成员应该比认不出的高")
        self.assertTrue(any("精准" in w for w in why))

    def test_unknown_unit_scores_zero(self):
        """查不到数据表的名字必须 0 分，不能猜、不能当 0 阶。"""
        st = base_state(money=99)
        sc, why = P.score_store_item({"idx": 0, "name": "完全不存在的干员", "cost": 2}, st)
        self.assertEqual(sc, 0.0)
        self.assertIn("都查不到", why[0])

    def test_main_bond_member_wins(self):
        """主线盟约成员要压过同阶的无关干员。"""
        st = base_state(money=99, bonds={"坚守": 10})
        st["focus"] = "坚守"
        a, _ = P.score_store_item({"idx": 0, "name": "角峰", "cost": 2}, st)   # kjeragShip+steadShip
        b, _ = P.score_store_item({"idx": 1, "name": "慕斯", "cost": 2}, st)   # victoriaShip
        self.assertGreater(a, b, "「坚守」是主线，角峰该更高")


class TestPlan(unittest.TestCase):
    def test_upgrade_on_1_3_5_7(self):
        for r in (1, 3, 5, 7):
            acts = P.plan(base_state(round=r, money=99, level=0, level_cost=4))
            self.assertEqual(acts[0]["op"], "upgrade", f"第 {r} 回合应该升本")
        for r in (2, 4, 6, 8):
            acts = P.plan(base_state(round=r, money=99, level=0, level_cost=4))
            self.assertNotEqual(acts[0]["op"], "upgrade", f"第 {r} 回合不该升本")

    def test_no_upgrade_past_cap(self):
        acts = P.plan(base_state(round=7, money=99, level=5, level_cost=9))
        self.assertNotIn("upgrade", [a["op"] for a in acts])

    def test_always_ends_with_ready(self):
        for st in (base_state(), base_state(money=0), base_state(round=9, money=50)):
            self.assertEqual(P.plan(st)[-1]["op"], "ready")

    def test_pure_function(self):
        st = base_state()
        self.assertEqual(P.plan(st), P.plan(st), "同样输入必须同样输出")

    def test_does_not_mutate_input(self):
        st = base_state()
        snapshot = {k: (dict(v) if isinstance(v, dict) else
                        (list(v) if isinstance(v, list) else v)) for k, v in st.items()}
        P.plan(st)
        self.assertEqual(st["money"], snapshot["money"])
        self.assertEqual(len(st["store"]), len(snapshot["store"]))

    def test_spends_money_before_ready(self):
        # 钱 9、两张 2 费 → 应该全买掉，别把钱带进战斗（会被清空）
        acts = P.plan(base_state(round=4, money=9, level_cost=None))
        bought = [a for a in acts if a["op"] == "buy"]
        self.assertEqual(len(bought), 2, "买得起的都该买")


if __name__ == "__main__":
    unittest.main()

