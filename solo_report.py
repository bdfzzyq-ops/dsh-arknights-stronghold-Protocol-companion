"""Summarize a single local run without copying OCR text or account details."""
import json
import re
import sys
from pathlib import Path


def summarize(lines):
    results = []
    recoveries = []
    for line in lines:
        match = re.search(r"\[自动对账自愈\] R(\d+) ", line)
        if match:
            recoveries.append(int(match[1]))
        match = re.search(r"\[对局结算\] 第 \d+ 局结束：(模拟中断|模拟通关|通关)\s*\| 最后休整回合 R(\d+) \| 策略=(band_\w+) \|", line)
        if match:
            results.append(match.groups())
    if len(results) != 1:
        raise ValueError("需要单局日志中一条可识别的结算记录")
    result, last, strategy = results[0]
    return dict(result=result, last_rest=int(last), strategy=strategy, recovered_rounds=recoveries)


if __name__ == "__main__":
    with Path(sys.argv[1]).open(encoding="utf-8-sig") as stream:
        print(json.dumps(summarize(stream), ensure_ascii=False))
