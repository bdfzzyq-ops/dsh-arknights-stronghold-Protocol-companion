# -*- coding: utf-8 -*-
"""四项基础操作验收：place / equip / replace / sell，各跑 N 次并统计成功率。

判定口径全部读 battle.py 的返回值，不靠肉眼：
    place   -> on_tile   （落点前后差分块够大 = 真落上去了）
    equip   -> placed    （落点有变化）或 replaced（装备栏满、走了替换分支）
    replace -> on_tile   （收回整备区再放回原位）
    sell    -> panel_closed（点「出售」后面板消失）

库存不够就按实有数量跑，报告里写清「计划 N / 实跑 M」，不凑数。

用法：
    python tools/accept_ops.py --n 5
    python tools/accept_ops.py --n 5 --only place replace
    python tools/accept_ops.py --dry            # 只探库存，不动手
    python tools/accept_ops.py --serial 127.0.0.1:16384
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from core import battle, screens            # noqa: E402
from core.device import Device              # noqa: E402

SHOTS = ROOT / "shots"
LOGS = ROOT / "logs"
OPS = ("place", "equip", "replace", "sell")


def stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def snap(dev, tag: str) -> str:
    SHOTS.mkdir(exist_ok=True)
    p = SHOTS / f"accept-{stamp()}-{tag}.png"
    dev.capture_png(p)
    return str(p)


def stock(dev):
    """数一遍整备区：返回 (png, units, equips)。

    units 用 `bench_units_px` 的像素连通块——实测这是唯一稳的：手牌只在右下那块
    （x≈1000~1600），牌一多就叠两排（y≈830 / y≈533）。每个元素是 (k, j, cx, cy)：
    k/j 只是最近的手牌格号（留档用），cx/cy 才是抓取点。
    equips 恒返回空：`bench_equip` 那 5 格的几何是早期误标（实测装备和干员同排、
    都在 y≈780~910、x≈1390/1550），两种牌像素上分不开，装备一律从 units 里挑最右块试。
    """
    png = snap(dev, "stock")
    blobs = battle.bench_units_px(png)
    slots = battle.bench_slots("high", nature="bench_unit")
    units = []
    for cx, cy, _w, _h in blobs:
        k, j = min(slots, key=lambda s: abs(s[2] - cx))[:2]
        units.append((k, j, int(cx), int(cy)))
    return png, units, []


def ground_pool():
    """可站的地面格，按 (k,j) 稳定排序——每轮换一格，避免"目标已被占"。"""
    doc = battle.load_layer("ground")
    cells = [(c["k"], c["j"]) for c in doc["cells"] if c.get("nature") == "ground"]
    if not cells:
        cells = [(c["k"], c["j"]) for c in doc["cells"] if c.get("nature") == "unknown"]
    return sorted(cells)


def free_bench(units):
    """整备区里空着的 bench_unit 位（replace 收回用）。units 元素是 (k,j,cx,cy)。"""
    allk = [k for k, _j, _x, _y in battle.bench_slots("high", nature="bench_unit")]
    used = {u[0] for u in units}
    free = [k for k in allk if k not in used]
    return free[0] if free else None


GROUND_DARK = 2000        # 地面格上有干员时 _dark_px(pad=60) 的实测下限


def occupied_ground(dev, pool):
    """地上哪些格站着干员。

    判据用 `_dark_px(pad=60) > GROUND_DARK`，不用 bench_unit_at、也不用 unit_at：
    - bench_unit_at 是整备区判据（局部 std>55），挪到地面格上会满屏误报；
    - unit_at 的暗像素门槛只有 120，地面格线阴影就够，空格也照样返回坐标。
    实测一轮（空地 11 格 + 2 名干员）：干员格 2737 / 3635，其余 0~1786。
    """
    png = snap(dev, "ground-scan")
    out = []
    for k, j in pool:
        x, y = battle.cell_pt(png, "ground", k, j)
        if battle._dark_px(png, int(x), int(y), pad=60) > GROUND_DARK:
            out.append((k, j))
    return out


# ---------------- 四项 ----------------
def run_place(dev, n: int, pool, rec):
    for i in range(n):
        _png, units, _eq = stock(dev)
        if not units:
            rec["note"] = "整备区没干员了，提前停"
            break
        # 关键：目标格必须现在就是空的。上一轮放过的人还站在那，
        # 再往同格拖只会被游戏拒收（landing px 只有几百），白送一次失败。
        occ = set(occupied_ground(dev, pool))
        free = [c for c in pool if c not in occ]
        if not free:
            rec["note"] = "地面格全占满了，提前停"
            break
        k, j = free[i % len(free)]
        t0 = time.time()
        try:
            u = units[0]
            r = battle.place(dev, k, j, layer="ground", grab=(u[2], u[3]))
            ok = bool(r.get("on_tile"))
            rec["runs"].append({"i": i + 1, "target": [k, j], "slot": r["slot"],
                                "pick": r.get("pick"), "landing": r.get("landing"), "ok": ok,
                                "sec": round(time.time() - t0, 1)})
        except Exception as e:                      # noqa: BLE001
            rec["runs"].append({"i": i + 1, "target": [k, j], "ok": False,
                                "err": f"{type(e).__name__}: {e}"})
        print(f"  place {i+1}/{n} -> ({k},{j}) ok={rec['runs'][-1]['ok']}")


def run_equip(dev, n: int, pool, rec):
    """装备：从整备区最右那块抓起，拖到场上干员身上。

    整备区里装备牌和干员牌同排、像素上分不开，所以这里不挑"是不是装备"，
    直接用最右块试挂——挂上了就是装备，挂不上说明那块也是干员（会记 ok=False）。
    目标必须是有干员的格：装备是穿在人身上的，拖到空格等于丢牌。
    """
    for i in range(n):
        _png, units, _eq = stock(dev)
        if not units:
            rec["note"] = "整备区没牌了，提前停"
            break
        occ = occupied_ground(dev, pool)
        if not occ:
            rec["note"] = "场上没有干员可以挂装备，提前停"
            break
        k, j = occ[i % len(occ)]
        t0 = time.time()
        got, tried = None, []
        for u in reversed(units):        # 从右往左试：装备牌通常排在干员右边
            tried.append([int(u[2]), int(u[3])])
            try:
                r = battle.equip(dev, k, j, layer="ground", grab=(u[2], u[3]))
            except Exception as e:                  # noqa: BLE001
                rec["runs"].append({"i": i + 1, "target": [k, j], "grab": [u[2], u[3]],
                                    "ok": False, "err": f"{type(e).__name__}: {e}"})
                got = None
                break
            if r.get("on_tile") or r.get("replaced"):
                got = r
                break
        if got is not None:
            rec["runs"].append({"i": i + 1, "target": [k, j], "grab": got.get("start"),
                                "landing": got.get("landing"), "replaced": got.get("replaced"),
                                "tried": tried, "ok": True,
                                "sec": round(time.time() - t0, 1)})
        elif rec["runs"] and rec["runs"][-1].get("i") == i + 1:
            pass                          # 上一分支已经记过异常
        else:
            rec["runs"].append({"i": i + 1, "target": [k, j], "tried": tried,
                                "ok": False, "why": "no_grab_worked",
                                "sec": round(time.time() - t0, 1)})
        print(f"  equip {i+1}/{n} -> ({k},{j}) ok={rec['runs'][-1]['ok']} tried={len(tried)}")


def run_replace(dev, n: int, targets, rec, pool=()):
    """targets：场上已有干员的格子 (k,j)。没给就先 place 一个当靶子，再扫地面格。"""
    if not targets and pool:
        _png, units, _eq = stock(dev)
        if units:
            k, j = pool[0]
            try:
                u = units[0]
                r = battle.place(dev, k, j, layer="ground", grab=(u[2], u[3]))
                if r.get("on_tile"):
                    targets = [(k, j)]
                    print(f"  [replace] 先 place 一个当靶子 ({k},{j})")
            except Exception as e:                  # noqa: BLE001
                print(f"  [replace] 打靶失败 {type(e).__name__}: {e}")
        if not targets:
            targets = occupied_ground(dev, pool)
            if targets:
                print(f"  [replace] 现场扫到场上干员 {targets}")
    if not targets:
        rec["note"] = "场上没有可替换的干员（整备区空、地面也扫不到）"
        return
    for i in range(n):
        k, j = targets[i % len(targets)]
        _png, units, _eq = stock(dev)
        back = free_bench(units)
        if back is None:
            rec["note"] = "整备区已满，没有回收位"
            break
        t0 = time.time()
        try:
            r = battle.replace(dev, k, j, layer="ground", back_slot=back)
            ok = bool(r.get("on_tile"))
            rec["runs"].append({"i": i + 1, "target": [k, j], "back_slot": back,
                                "landing": r.get("landing"), "ok": ok,
                                "sec": round(time.time() - t0, 1)})
        except Exception as e:                      # noqa: BLE001
            rec["runs"].append({"i": i + 1, "target": [k, j], "ok": False,
                                "err": f"{type(e).__name__}: {e}"})
        print(f"  replace {i+1}/{n} ({k},{j}) back={back} ok={rec['runs'][-1]['ok']}")


def run_sell(dev, n: int, rec):
    """卖整备区里多出来的干员（最后跑，避免打断前面的验收）。

    点击位每次都要重新取：卖走一张之后剩下的牌会重排，沿用上一次的坐标会点到
    空地（表现为 no_sell_button）。所以失败时重新数一遍再补一枪。
    """
    for i in range(n):
        png, units, _eq = stock(dev)
        if not units:
            rec["note"] = "整备区没牌了，提前停"
            break
        k, j, cx, cy = units[-1]
        t0 = time.time()
        got = None
        for attempt in range(2):
            try:
                r = battle.sell(dev, pos=(cx, cy))
            except Exception as e:                  # noqa: BLE001
                r = {"ok": False, "why": f"{type(e).__name__}: {e}"}
            if r.get("ok"):
                got = r
                break
            if r.get("why") == "no_sell_button" and attempt == 0:
                png, units2, _eq = stock(dev)       # 重排了 → 重新取位
                if not units2:
                    got = r
                    break
                k, j, cx, cy = units2[-1]
                continue
            got = r
            break
        rec["runs"].append({"i": i + 1, "slot": [k, j], "at": [cx, cy],
                            "ok": bool(got and got.get("ok")), "why": got.get("why") if got else None,
                            "sec": round(time.time() - t0, 1)})
        print(f"  sell {i+1}/{n} at=({cx},{cy}) ok={rec['runs'][-1]['ok']}")


def summarize(rec: dict) -> dict:
    runs = rec.get("runs", [])
    ok = sum(1 for r in runs if r.get("ok"))
    return {"op": rec["op"], "planned": rec["planned"], "ran": len(runs),
            "ok": ok, "rate": round(ok / len(runs), 3) if runs else None,
            "note": rec.get("note")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=5, help="每项跑几次（默认 5）")
    ap.add_argument("--only", nargs="*", choices=list(OPS), default=list(OPS))
    ap.add_argument("--dry", action="store_true", help="只探库存，不动手")
    ap.add_argument("--serial", default="127.0.0.1:16384")
    args = ap.parse_args()

    dev = Device(serial=args.serial)
    png = snap(dev, "pre")
    try:
        st = screens.detect(battle.load(png))
    except Exception as e:                          # noqa: BLE001
        st = {"err": f"{type(e).__name__}: {e}"}
    print(f"当前画面: {st}")

    png, units, equips = stock(dev)
    pool = ground_pool()
    print(f"整备区干员位 {[u[0] for u in units]}")
    print(f"整备区装备位 {[e[0] for e in equips]}")
    print(f"地面可站格 {len(pool)} 个: {pool[:6]}{'...' if len(pool) > 6 else ''}")
    if args.dry:
        return 0

    report = {"at": stamp(), "serial": args.serial, "planned_n": args.n,
              "stock": {"units": [list(u) for u in units],
                        "equips": [list(e) for e in equips]},
              "ops": []}
    LOGS.mkdir(exist_ok=True)

    placed = []
    if "place" in args.only:
        rec = {"op": "place", "planned": args.n, "runs": []}
        run_place(dev, args.n, pool, rec)
        placed = [(r["target"][0], r["target"][1]) for r in rec["runs"] if r.get("ok")]
        report["ops"].append(summarize(rec))
        report["place_runs"] = rec["runs"]

    if "replace" in args.only:
        rec = {"op": "replace", "planned": args.n, "runs": []}
        run_replace(dev, args.n, placed, rec, pool)
        report["ops"].append(summarize(rec))
        report["replace_runs"] = rec["runs"]

    if "equip" in args.only:
        rec = {"op": "equip", "planned": args.n, "runs": []}
        run_equip(dev, args.n, pool, rec)
        report["ops"].append(summarize(rec))
        report["equip_runs"] = rec["runs"]

    if "sell" in args.only:
        rec = {"op": "sell", "planned": args.n, "runs": []}
        run_sell(dev, args.n, rec)
        report["ops"].append(summarize(rec))
        report["sell_runs"] = rec["runs"]

    out = LOGS / f"accept-{report['at']}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n================ 验收汇总 ================")
    allok = 0
    allrun = 0
    for s in report["ops"]:
        line = f"{s['op']:<8} 计划 {s['planned']} / 实跑 {s['ran']} / 成功 {s['ok']}"
        if s["rate"] is not None:
            line += f"  成功率 {s['rate']*100:.0f}%"
        if s["note"]:
            line += f"  [{s['note']}]"
        print(line)
        allok += s["ok"]
        allrun += s["ran"]
    if allrun:
        print(f"合计     {allok}/{allrun} = {allok/allrun*100:.1f}%")
    print(f"报告 {out}")
    return 0 if allrun and allok == allrun else 2


if __name__ == "__main__":
    raise SystemExit(main())
