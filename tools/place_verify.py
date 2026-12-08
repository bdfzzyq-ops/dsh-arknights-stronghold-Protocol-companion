"""place_verify：place 之后用 scan 打开该格验证实际落位（考虑相机偏移）。"""
import sys
import time

sys.path.insert(0, r"D:\卫戍协议伴侣")
sys.path.insert(0, r"D:\卫戍协议伴侣\tools")
import sync_board as sb  # noqa: E402
from core import battle  # noqa: E402
from core.device import Device  # noqa: E402


def place_verify(dev, k, j, slot, facing="right", layer="ground", cell=None):
    r = battle.place(dev, k, j, layer=layer, slot=slot, facing=facing)
    time.sleep(1.0)
    ck, cj = cell or (k, j)
    png, st = battle.settle(dev)
    x, y = battle.cell_center(layer, ck, cj)
    x, y = int(x + st["dx"]), int(y + st["dy"])
    dev.tap(x, y)
    time.sleep(1.1)
    shot = f"shots/verify/{ck}_{cj}.png"
    dev.capture_png(shot)
    ok = sb.has_panel(shot)
    info = {"face": sb.face_dir(shot, x, y), "equip": sb.equip_count(shot)} if ok else None
    dev.tap(1850, 700)
    time.sleep(0.4)
    return {"place": r.get("on_tile"), "px": int(r["landing"]["px"]), "panel": bool(ok), "info": info, "shot": shot}


if __name__ == "__main__":
    d = Device("127.0.0.1:16384")
    slot = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    print(place_verify(d, 5, 6, slot))
