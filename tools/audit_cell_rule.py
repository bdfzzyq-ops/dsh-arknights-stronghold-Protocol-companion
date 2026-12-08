"""检查「定位铁律」有没有落实到脚本：动作函数里不许出现裸坐标。

规则：place / equip / sell / replace 这四个动作函数（及其内部的局部函数）
      不得直接调用 dev.tap / dev.drag_dd / dev.drag / dev.swipe；
      坐标只能来自 cell_pt / tap_cell / drag_cell / drag_between / facing_push。

用法：python tools/audit_cell_rule.py   → 通过退出码 0，违规退出码 1
"""
import ast
import sys

PATH = "core/battle.py"
ACTIONS = {"place", "equip", "sell", "replace"}
RAW = {"tap", "drag_dd", "drag", "swipe", "long_press", "gesture"}
ALLOWED_CALLERS = {"cell_pt", "tap_cell", "drag_cell", "drag_between", "facing_push",
                   "drag_from_px"}


def is_raw(call: ast.Call) -> bool:
    f = call.func
    return (isinstance(f, ast.Attribute) and f.attr in RAW
            and isinstance(f.value, ast.Name) and f.value.id == "dev")


def main() -> int:
    tree = ast.parse(open(PATH, encoding="utf-8").read())
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in ACTIONS:
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call) and is_raw(sub):
                    bad.append((node.name, sub.lineno, ast.unparse(sub)[:70]))
    # 同时确认唯一坐标入口存在
    names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    missing = ALLOWED_CALLERS - names
    if bad:
        print("违规：动作函数里出现了裸坐标调用")
        for fn, ln, code in bad:
            print(f"  {PATH}:{ln} in {fn}() → {code}")
        return 1
    if missing:
        print("缺少坐标入口函数：", ", ".join(sorted(missing)))
        return 1
    print(f"通过：{sorted(ACTIONS)} 全部只走格子中心入口 {sorted(ALLOWED_CALLERS)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
