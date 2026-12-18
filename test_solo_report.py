import unittest
from solo_report import summarize

class ReportTests(unittest.TestCase):
    row = "[对局结算] 第 1 局结束：模拟中断 | 最后休整回合 R9 | 策略=band_amiya | 本次累计 通关 0"

    def test_interrupted(self):
        self.assertEqual(summarize(["[自动对账自愈] R7 核对", self.row]),
                         dict(result="模拟中断", last_rest=9, strategy="band_amiya", recovered_rounds=[7]))

    def test_not_single_settlement(self):
        for lines in (["任务执行结束"], [self.row, self.row]):
            with self.assertRaises(ValueError):
                summarize(lines)
