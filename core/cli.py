#!/usr/bin/env python
"""arknights-pilot 命令行：AI 的所有动作都从这里进出。

用法（全部在仓库根目录跑）：
  python core/cli.py info
  python core/cli.py shot --out shots/now.png
  python core/cli.py tap 960 540
  python core/cli.py swipe 500 900 800 400 --ms 400
  python core/cli.py match --template assets/templates/ready.png
  python core/cli.py tile 3 2
  python core/cli.py act plan.json --dry
  python core/cli.py act plan.json

设计前提：AI 只负责「选择」（买谁、放哪、朝哪个方向），像素坐标由 calib.json 与 grid.py 决定，
所以同一套决策在任何一次运行里都落在同一个像素上。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core import actions, grid, touch, vision  # noqa: E402
from core.device import Device  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def out(obj, as_json: bool = True):
    if as_json:
        print(json.dumps(obj, ensure_ascii=False))
    else:
        for k, v in obj.items():
            print(f"{k}: {v}")


def resolve(calib: dict, dotted: str):
    """兼容旧调用：真正实现在 core/grid.py::resolve_xy。"""
    return grid.resolve_xy(calib, dotted)


def build_device(args) -> Device:
    return Device(serial=getattr(args, "serial", None))


# --------------------------- 子命令 ---------------------------

def cmd_info(args):
    d = build_device(args)
    w, h = d.size()
    out(
        {
            "adb": d.adb,
            "serial": d.serial,
            "resolution": [w, h],
            "arknights_installed": d.is_arknights(),
            "foreground": d.foreground()[:200],
            "calib_ready": grid.check(grid.load()) == [],
            "calib_missing": grid.check(grid.load()),
        }
    )


def cmd_shot(args):
    d = build_device(args)
    rgb, meta = d.capture_rgb()
    if args.crop:
        x, y, w, h = [int(v) for v in args.crop.split(",")]
        rgb = rgb[y : y + h, x : x + w]
    if args.scale and args.scale != 1.0:
        from PIL import Image

        rgb = vision.np.array(
            Image.fromarray(rgb).resize(
                (int(rgb.shape[1] * args.scale), int(rgb.shape[0] * args.scale))
            )
        )
    dest = Path(args.out) if args.out else ROOT / "shots" / time.strftime("shot-%H%M%S.png")
    dest.parent.mkdir(parents=True, exist_ok=True)
    from PIL import Image

    Image.fromarray(rgb).save(dest)
    out({"path": str(dest), "shape": list(rgb.shape), "capture_ms": meta["ms"]})


def cmd_tap(args):
    d = build_device(args)
    ms = d.tap(args.x, args.y)
    out({"tapped": [args.x, args.y], "ms": round(ms, 1)})


def cmd_tapmany(args):
    d = build_device(args)
    pts = []
    for chunk in args.points.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        x, y = chunk.split(",")
        pts.append((int(x), int(y)))
    ms = d.tap_many(pts, gap_ms=args.gap)
    out({"tapped": pts, "ms": round(ms, 1)})


def cmd_swipe(args):
    d = build_device(args)
    ms = d.swipe(args.x1, args.y1, args.x2, args.y2, args.ms)
    out({"swipe": [args.x1, args.y1, args.x2, args.y2], "duration": args.ms, "ms": round(ms, 1)})


def cmd_type(args):
    """往当前焦点输入文字（房间号、搜索框）。只输入数字/字母这类，别用来输密码。"""
    d = build_device(args)
    ms = d.text(args.value)
    out({"typed": args.value, "ms": round(ms, 1)})


def cmd_state(args):
    from core import screens

    d = build_device(args)
    rgb, _ = d.capture_rgb()
    st, sc, xy, detail = screens.detect(rgb)
    top = dict(sorted(detail.items(), key=lambda kv: -kv[1])[:6])
    out({"state": st.value, "score": round(sc, 3), "xy": list(xy), "top": top})


def cmd_back(args):
    out({"back_ms": round(build_device(args).back(), 1)})


def cmd_key(args):
    out({"key_ms": round(build_device(args).key(args.code), 1)})


def cmd_match(args):
    d = build_device(args)
    screen, meta = d.capture_rgb()
    tpl = vision.load_rgb(args.template)
    hits = vision.match(screen, tpl, args.threshold)
    result = {"template": args.template, "hits": [vision.center(h) + (round(h["score"], 3),) for h in hits]}
    if args.out:
        vision.save_rgb(vision.annotate(screen, hits, [Path(args.template).stem] * len(hits)), args.out)
        result["annotated"] = args.out
    out(result)


def cmd_tile(args):
    calib = grid.load()
    missing = [m for m in ("field.corners.left", "field.corners.top", "field.corners.right", "field.corners.bottom") if not resolve(calib, m)]
    if missing:
        out({"error": "还没标定菱形战场四角", "missing": missing, "how": "见 docs/CALIBRATION.md"})
        return
    x, y = grid.tile_center(calib, args.col, args.row)
    out({"tile": [args.col, args.row], "xy": [x, y]})


def cmd_calib(args):
    calib = grid.load(args.file)
    if args.set:
        dotted, value = args.set
        node = calib
        parts = dotted.split(".")
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        if value.lower() == "null":
            node[parts[-1]] = None
        elif "," in value:
            node[parts[-1]] = [int(v) for v in value.split(",")]
        else:
            node[parts[-1]] = value if not value.isdigit() else int(value)
        p = grid.save(calib, args.file)
        out({"saved": str(p), "set": dotted, "value": node[parts[-1]]})
    else:
        out({"calib": calib, "missing": grid.check(calib)}, as_json=True)


def cmd_act(args):
    """执行决策清单。清单由 AI 写，脚本只负责落地。"""
    calib = grid.load(args.calib or None)
    d = build_device(args)
    ctx = actions.Ctx(dev=d, calib=calib)
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    steps = plan.get("steps") or plan.get("decisions") or []
    log = []
    for i, st in enumerate(steps):
        op = st.get("op")
        entry = {"i": i, "op": op, "dry": bool(args.dry)}
        try:
            if op == "tap":
                target = st.get("xy") or st.get("target")
                xy = ctx.xy(target) if target else None
                if not xy:
                    raise ValueError(f"找不到坐标: {st.get('target')}")
                entry["xy"] = xy
                g = actions.build("click", ctx, target=xy)
                entry["gesture"] = g.script()
                if not args.dry:
                    d.gesture(g)
            elif op == "buy":
                slots = (calib.get("shop") or {}).get("slots") or []
                idx = int(st["slot"])
                if idx >= len(slots):
                    raise ValueError(f"商店槽位 {idx} 未标定（已标 {len(slots)} 个）")
                entry["xy"] = slots[idx]
                confirm = st.get("confirm", False)
                g = actions.build(
                    "buy",
                    ctx,
                    slot=tuple(slots[idx]),
                    confirm="screens.battle.确认购买" if confirm else None,
                )
                entry["gesture"] = g.script()
                if not args.dry:
                    d.gesture(g)
            elif op == "card":
                cards = (calib.get("operator_bar") or {}).get("cards") or []
                idx = int(st["card"])
                if idx >= len(cards):
                    raise ValueError(f"干员卡 {idx} 未标定（已标 {len(cards)} 张）")
                entry["xy"] = cards[idx]
                if not args.dry:
                    d.tap(*cards[idx])
            elif op == "deploy":
                # 拿起→拖→松手→选朝向，全部交给 actions.place（一段手势，中途不能抬手指）
                src = st.get("xy") or st.get("from")
                if src is None:
                    cards = (calib.get("operator_bar") or {}).get("cards") or []
                    idx = int(st["card"])
                    if idx >= len(cards):
                        raise ValueError(f"干员卡 {idx} 未标定")
                    src = tuple(cards[idx])
                elif isinstance(src, (list, tuple)):
                    src = tuple(src)
                else:
                    src = ctx.xy(src)
                tile = st.get("tile")
                tx, ty = ctx.tile(tile if not isinstance(tile, (list, tuple)) else tuple(tile))
                entry["from"], entry["to"] = list(src), [tx, ty]
                g = actions.build(
                    "place",
                    ctx,
                    src=src,
                    tile=(tx, ty),
                    facing=st.get("facing"),
                    hold_ms=int(st.get("hold_ms", 900)),
                )
                entry["gesture"] = g.script()
                if not args.dry:
                    d.gesture(g)
            elif op == "skill":
                tx, ty = grid.tile_center(calib, st["tile"][0], st["tile"][1])
                btn = (calib.get("skill") or {}).get("button")
                if not btn:
                    raise ValueError("技能按钮未标定")
                entry["xy"] = [tx, ty]
                if not args.dry:
                    d.tap(tx, ty)
                    time.sleep(0.25)
                    d.tap(*btn)
            elif op == "type":
                entry["value"] = st.get("value")
                if not args.dry:
                    d.text(str(st.get("value", "")))
            elif op == "state":
                from core import screens

                entry["state"] = screens.detect(d, threshold=st.get("threshold", 0.85))
            elif op == "wait":
                entry["seconds"] = st.get("seconds", 1)
                if not args.dry:
                    time.sleep(float(st.get("seconds", 1)))
            elif op == "shot":
                p = ROOT / "shots" / st.get("name", time.strftime("act-%H%M%S.png"))
                if not args.dry:
                    d.capture_png(p)
                entry["path"] = str(p)
            else:
                raise ValueError(f"未知 op: {op}")
            entry["ok"] = True
        except Exception as e:  # 单步失败不炸整局，交回给 AI 决定
            entry["ok"] = False
            entry["error"] = str(e)
            log.append(entry)
            if args.stop_on_error:
                break
            continue
        log.append(entry)
    out({"steps": log, "count": len(log), "failed": sum(1 for x in log if not x["ok"])})



def cmd_actions(args):
    """列出动作层目录（不含坐标，纯元数据）。"""
    atoms = [n for n in dir(touch) if n.endswith("_gesture") and callable(getattr(touch, n))]
    out({"actions": actions.catalog(), "atom_builders": atoms})


def cmd_gesture(args):
    """把一段 JSON 手势组装成 adb 脚本；--dry 只回显不发送。"""
    from core import touch

    spec = json.loads(Path(args.json).read_text(encoding="utf-8")) if Path(args.json).exists() else json.loads(args.json)
    g = (
        touch.Gesture.from_atoms(spec["atoms"])
        if isinstance(spec, dict) and "atoms" in spec
        else touch.Gesture.from_json(spec)
    )
    script = g.script()
    result = {"script": script, "steps": len(script), "dry": bool(args.dry)}
    if not args.dry:
        d = build_device(args)
        result["elapsed"] = d.gesture(g)
    out(result)


def cmd_deploy(args):
    """放置干员：关商店 → settle → 自动/指定整备位 → 两段拖拽 → 量落点误差。"""
    from core.battle import place

    d = build_device(args)
    slot = args.slot if str(args.slot) == "auto" else int(args.slot)
    r = place(d, args.k, args.j, layer=args.layer, slot=slot, facing=args.facing)
    out(
        {
            "k": args.k,
            "j": args.j,
            "layer": args.layer,
            "slot": r["slot"],
            "facing": args.facing,
            "start": r["start"],
            "target": r["target"],
            "offset": r["offset"],
            "landing": r["landing"],
            "placed": r["placed"],
            "on_tile": r["on_tile"],
        }
    )


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ark", description="明日方舟陪玩：手和眼")
    ap.add_argument("--serial", default=None, help="adb serial，默认自动挑第一个设备")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("info").set_defaults(func=cmd_info)

    pa = sub.add_parser("actions", help="列出动作层目录")
    pa.set_defaults(func=cmd_actions)

    pg = sub.add_parser("gesture", help="执行一段 JSON 手势（--dry 只回显脚本）")
    pg.add_argument("json", help="JSON 文件路径或内联 JSON")
    pg.add_argument("--dry", action="store_true")
    pg.set_defaults(func=cmd_gesture)

    p = sub.add_parser("shot")
    p.add_argument("--out", default=None)
    p.add_argument("--crop", default=None, help="x,y,w,h")
    p.add_argument("--scale", type=float, default=1.0)
    p.set_defaults(func=cmd_shot)

    p = sub.add_parser("tap")
    p.add_argument("x", type=int)
    p.add_argument("y", type=int)
    p.set_defaults(func=cmd_tap)

    p = sub.add_parser("tapmany")
    p.add_argument("points", help='"100,200;300,400"')
    p.add_argument("--gap", type=int, default=120)
    p.set_defaults(func=cmd_tapmany)

    p = sub.add_parser("swipe")
    p.add_argument("x1", type=int)
    p.add_argument("y1", type=int)
    p.add_argument("x2", type=int)
    p.add_argument("y2", type=int)
    p.add_argument("--ms", type=int, default=300)
    p.set_defaults(func=cmd_swipe)

    p = sub.add_parser("type")
    p.add_argument("value", help="房间号/搜索词；只允许字母数字 _ . - 空格")
    p.set_defaults(func=cmd_type)

    p = sub.add_parser("state")
    p.set_defaults(func=cmd_state)

    sub.add_parser("back").set_defaults(func=cmd_back)

    p = sub.add_parser("key")
    p.add_argument("code")
    p.set_defaults(func=cmd_key)

    p = sub.add_parser("match")
    p.add_argument("--template", required=True)
    p.add_argument("--threshold", type=float, default=0.85)
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_match)

    p = sub.add_parser("tile")
    p.add_argument("col", type=float)
    p.add_argument("row", type=float)
    p.set_defaults(func=cmd_tile)

    p = sub.add_parser("calib")
    p.add_argument("--file", default=None)
    p.add_argument("--set", nargs=2, metavar=("PATH", "VALUE"), default=None)
    p.set_defaults(func=cmd_calib)

    p = sub.add_parser("act")
    p.add_argument("plan")
    p.add_argument("--calib", default=None)
    p.add_argument("--dry", action="store_true")
    p.add_argument("--stop-on-error", action="store_true")
    p.set_defaults(func=cmd_act)

    pd = sub.add_parser("deploy", help="放置干员：--k --j [--slot auto|K] [--layer] [--facing]")
    pd.add_argument("--k", type=int, required=True)
    pd.add_argument("--j", type=int, required=True)
    pd.add_argument("--slot", default="auto", help="整备区第几列（auto=自动挑有干员的）")
    pd.add_argument("--layer", default="ground", choices=["ground", "high"])
    pd.add_argument("--facing", default="right", choices=["right", "left", "up", "down"])
    pd.set_defaults(func=cmd_deploy)

    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()

