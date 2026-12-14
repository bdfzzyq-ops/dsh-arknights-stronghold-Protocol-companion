"""一次性补丁：把 core/flows.py 里的 autoplay 换成「一个休整期分几趟走」的版本。

跑完即可删。为什么单独写这个文件：PowerShell 没有 heredoc，长段 Python 直接内联容易
被引号和中文折腾坏，写成文件最稳。
"""
from __future__ import annotations

import pathlib

NEW = '''def autoplay(dev, max_rounds: int = 15, dry: bool = False, round0: int = 1,
             money0: int | None = None, poll: float = 2.0, passes: int = 4):
    """整局自动：每个休整期分几趟「读→决策→执行」，直到超轮数或失败。

    一个休整期必须分两趟走，因为商店开合会改变可见内容：
      趟 1（商店展开）：只买卡（buy/refresh/upgrade），执行完自动收店；
      趟 2（商店收起）：手牌可见，plan 才会排出 place，把整备区的干员放上场；
      后续趟：没事可做就只剩 ready，这时才准备就绪、进下一回合。

    回合数与资金都由这里记账，不依赖 OCR（模板还不全）：
    - 回合：进局置 round0，每次准备就绪成功 +1
    - 资金：回合开始 = policy.income_of(round)（实测 round1=4，吻合），按实际成交扣减
    OCR 读得出时以 OCR 为准；两者都在就顺手把当前帧数位存成模板（自监督补模板）。
    """
    from core import digits, policy, vision
    hist = []
    rnd = int(round0)
    money = money0 if money0 is not None else policy.income_of(rnd)
    tried = 0
    while rnd <= max_rounds and tried < max_rounds * passes * 3:
        tried += 1
        png = f"shots/auto-{time.strftime('%H%M%S')}.png"
        dev.capture_png(png)
        img = vision._load(png)
        st = read_state(dev, round_no=rnd, cards=True, money=money)
        if st.get("money") is not None:
            try:
                digits.learn(img, "money", int(st["money"]))
            except Exception:
                pass
            money = int(st["money"])
        if st.get("shop") is None:          # 不在休整期（战斗中/结算），等
            time.sleep(poll)
            continue
        acts = policy.plan(st)
        ops = [a.get("op") for a in acts]
        actionable = [a for a in acts if a["op"] in
                      ("buy", "refresh", "upgrade", "place", "sell", "equip", "swap")]
        if not actionable:
            run_plan(dev, [a for a in acts if a["op"] == "ready"], dry=dry,
                     shot_dir="shots/auto")
            hist.append({"round": rnd, "money": money, "ops": ops})
            print(f"[round {rnd}] money={money} ops={ops} -> 准备就绪")
            rnd += 1
            money = policy.income_of(rnd)
            for _ in range(90):
                time.sleep(poll)
                if state(dev)[0].name in ("rest", "battle_rest"):
                    break
            continue
        rec = run_plan(dev, actionable, dry=dry, shot_dir="shots/auto")
        for r in rec["acts"]:
            if r.get("ok") is not True:
                continue
            a = r["act"]
            if r["op"] == "buy":
                money -= int(a.get("cost") or 0)
            elif r["op"] == "refresh":
                money -= 1
            elif r["op"] == "upgrade":
                money -= int(a.get("cost") or 4)
        hist.append({"round": rnd, "money": money, "ops": ops,
                     "fails": [f["op"] for f in rec["fails"]]})
        print(f"[round {rnd}] money={money} ops={ops} fails={len(rec['fails'])}")
        if any(a["op"] == "buy" for a in actionable):
            ensure_shop(dev, "closed")
    return {"rounds": rnd - 1, "hist": hist}


'''


def main() -> int:
    p = pathlib.Path(__file__).resolve().parent.parent / "core" / "flows.py"
    s = p.read_text(encoding="utf-8")
    a = s.index("def autoplay(")
    b = s.index("# ---------------- CLI ----------------")
    p.write_text(s[:a] + NEW + s[b:], encoding="utf-8")
    print("patched autoplay: %d -> %d chars" % (b - a, len(NEW)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
