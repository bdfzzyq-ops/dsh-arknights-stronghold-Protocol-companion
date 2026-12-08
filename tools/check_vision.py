"""临时：用几张**1920×1080 原图**验 vision + policy 的名字清洗链路。"""
from core import policy as P
from core import vision as V

CASES = [
    ("shots/s26.png", ["雪祀之衣", "角峰", "摆渡人", "褐果"]),
    ("shots/_stock_test.png", ["盟约之币", "灰喉", "慕斯", "角峰"]),
    ("shots/flow-174912-verify.png", ["坚守盾牌", "角峰", "夏栎", "角峰"]),
]

total = ok = 0
for f, expect in CASES:
    cards = V.read_store(f)
    print(f"{f}")
    for c, e in zip(cards, expect):
        raw = c["name"]
        kind, u = P.classify_card(raw) if raw else (None, None)
        got = u["name"] if u else None
        total += 1
        hit = got == e
        ok += hit
        print(f"   {'✓' if hit else '✗'} raw={raw!r:16s} -> 清洗={got!r:8s} "
              f"期望={e!r:8s} tags={c['tags']}")
    print()
print(f"合计 {ok}/{total}")

