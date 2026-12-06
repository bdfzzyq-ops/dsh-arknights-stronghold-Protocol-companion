"""解析 tools/learn_gesture.py 录下来的 getevent 日志，还原手指轨迹。"""
from __future__ import annotations

import re
import sys

RX = re.compile(r"\[\s*(\d+\.\d+)\]\s+(\S+)\s+(\S+)\s+(\S+)")


def parse(path: str) -> None:
    events = []
    for line in open(path, encoding="utf-8", errors="ignore"):
        m = RX.search(line)
        if not m:
            continue
        t = float(m.group(1))
        typ = m.group(2)
        code = m.group(3)
        raw = m.group(4)
        if raw in ("DOWN", "UP"):
            val = 1 if raw == "DOWN" else 0
        else:
            val = int(raw, 16)
        events.append((t, typ, code, val))
    print("events", len(events))
    x = y = None
    segs = []
    cur = None
    for t, typ, code, val in events:
        if code == "ABS_MT_POSITION_X":
            x = val
        elif code == "ABS_MT_POSITION_Y":
            y = val
        elif code == "BTN_TOUCH":
            if val == 1:
                cur = {"down": t, "pts": []}
                segs.append(cur)
            elif val == 0 and cur is not None:
                cur["up"] = t
                cur = None
        if cur is not None and x is not None and y is not None:
            if not cur["pts"] or (t - cur["pts"][-1][0]) > 0.04:
                cur["pts"].append((t, x, y))
    for i, s in enumerate(segs):
        pts = s["pts"]
        if len(pts) < 2:
            print(i, "tiny", pts[:1])
            continue
        dur = s.get("up", pts[-1][0]) - s["down"]
        print(
            "seg%d dur=%.2fs start=(%d,%d) end=(%d,%d) n=%d"
            % (i, dur, pts[0][1], pts[0][2], pts[-1][1], pts[-1][2], len(pts))
        )
        head = pts[:8]
        tail = pts[-6:] if len(pts) > 14 else []
        for p in head:
            print("   %+.2fs (%d,%d)" % (p[0] - s["down"], p[1], p[2]))
        if tail:
            print("   ...")
            for p in tail:
                print("   %+.2fs (%d,%d)" % (p[0] - s["down"], p[1], p[2]))


if __name__ == "__main__":
    parse(sys.argv[1])
