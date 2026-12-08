"""棋盘状态台账：场上/整备区的干员与装备，随每次操作同步。

用法：
    python tools/board.py show
    python tools/board.py set 4,6 烈夏
    python tools/board.py clear 4,6
    python tools/board.py bench 青枳 折桠
    python tools/board.py sell 深靛
"""
import json
import sys
from pathlib import Path

P = Path(r"D:\卫戍协议伴侣\docs\board_state.json")


def load():
    if P.exists():
        return json.loads(P.read_text(encoding="utf-8"))
    return {"round": 0, "field": {}, "bench": [], "equip": {}, "money": 0}


def save(st):
    P.parent.mkdir(parents=True, exist_ok=True)
    P.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    st = load()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "show"
    if cmd == "show":
        print(json.dumps(st, ensure_ascii=False, indent=2))
        return
    if cmd == "set":
        pos, name = sys.argv[2], sys.argv[3]
        st["field"][pos] = name
        if name in st["bench"]:
            st["bench"].remove(name)
    elif cmd == "clear":
        st["field"].pop(sys.argv[2], None)
    elif cmd == "bench":
        st["bench"] = sys.argv[2:]
    elif cmd == "sell":
        name = sys.argv[2]
        for pos, v in list(st["field"].items()):
            if v == name:
                st["field"].pop(pos)
        if name in st["bench"]:
            st["bench"].remove(name)
    elif cmd == "round":
        st["round"] = int(sys.argv[2])
    elif cmd == "money":
        st["money"] = int(sys.argv[2])
    elif cmd == "equip":
        st["equip"][sys.argv[2]] = sys.argv[3]
    save(st)
    print(json.dumps(st, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
