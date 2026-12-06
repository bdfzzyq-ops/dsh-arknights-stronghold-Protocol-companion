"""设备层：只管「手」——连 adb、截屏、点、滑、按返回。

设计原则：
- 坐标一律按 1920x1080 标定（模拟器固定分辨率，不缩放）。
- 截屏走 raw 而不是 png：png 要在设备端编码，实测 1221ms；raw 直接取帧缓冲，实测 563ms。
- 一次 shell 里塞多个 input，减少 adb round-trip（每次 round-trip 约 130ms）。
"""

from __future__ import annotations

import os
import struct
import subprocess
import time
from pathlib import Path

import numpy as np

CREATE_NO_WINDOW = 0x08000000


def find_adb() -> str:
    env = os.environ.get("ARK_ADB")
    if env and Path(env).exists():
        return env
    for cand in (
        r"D:\leidian\LDPlayer14\adb.exe",
        r"D:\leidian\LDPlayer9\adb.exe",
        r"C:\leidian\LDPlayer14\adb.exe",
    ):
        if Path(cand).exists():
            return cand
    return "adb"


class Device:
    def __init__(self, serial: str | None = None, adb: str | None = None):
        self.adb = adb or find_adb()
        self.serial = serial or os.environ.get("ARK_SERIAL") or ""
        if not self.serial:
            self.serial = self._pick_serial()

    # ---------- 底层 ----------
    def _run(self, args: list[str], timeout: int = 30, binary: bool = False):
        cmd = [self.adb] + ([f"-s", self.serial] if self.serial else []) + args
        return subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )

    def _pick_serial(self) -> str:
        out = subprocess.run(
            [self.adb, "devices"],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=CREATE_NO_WINDOW,
        ).stdout
        devs = [ln.split("\t")[0] for ln in out.splitlines()[1:] if "\tdevice" in ln]
        if not devs:
            raise RuntimeError(
                "没有可用设备。先启动雷电模拟器，再跑 tools/bootstrap.ps1。adb: " + self.adb
            )
        return devs[0]

    def shell(self, *args: str) -> str:
        r = self._run(["shell", *args], timeout=30)
        return r.stdout.decode("utf-8", "replace")

    def shell_batch(self, commands: list[str]) -> float:
        """把多条 input 塞进一个 shell，省掉每条 130ms 的握手。"""
        t0 = time.perf_counter()
        self._run(["shell", "; ".join(commands)], timeout=60)
        return (time.perf_counter() - t0) * 1000

    # ---------- 眼 ----------
    def capture_raw(self) -> tuple[np.ndarray, dict]:
        """返回 (RGBA ndarray[h,w,4], meta)。Android 9 头 12B，10+ 头 16B。"""
        t0 = time.perf_counter()
        r = self._run(["exec-out", "screencap"], timeout=30)
        data = r.stdout
        if len(data) < 16:
            raise RuntimeError("screencap 返回空数据:" + r.stderr.decode("utf-8", "replace")[:200])
        w, h = struct.unpack("<II", data[:8])
        header = 12 if len(data) >= w * h * 4 + 12 and len(data) != w * h * 4 + 16 else 16
        body = data[header : header + w * h * 4]
        rgba = np.frombuffer(body, dtype=np.uint8).reshape(h, w, 4)
        meta = {
            "w": w,
            "h": h,
            "ms": round((time.perf_counter() - t0) * 1000, 1),
            "header": header,
        }
        return rgba, meta

    def capture_rgb(self) -> tuple[np.ndarray, dict]:
        rgba, meta = self.capture_raw()
        return rgba[:, :, [0, 1, 2]].copy(), meta

    def capture_png(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        t0 = time.perf_counter()
        r = self._run(["exec-out", "screencap", "-p"], timeout=30)
        p.write_bytes(r.stdout)
        return p

    def size(self) -> tuple[int, int]:
        out = self.shell("wm", "size")
        # Physical size: 1920x1080
        for token in str(out).replace(":", " ").split():
            if "x" in token and token.replace("x", "").isdigit():
                w, h = token.split("x")
                return int(w), int(h)
        return 1920, 1080

    def foreground(self) -> str:
        out = self.shell("dumpsys", "activity", "activities")
        for line in str(out).splitlines():
            if "mResumedActivity" in line or "topResumedActivity" in line:
                return line.strip()
        return ""

    # ---------- 手 ----------
    def tap(self, x: int, y: int) -> float:
        return self.shell_batch([f"input tap {int(x)} {int(y)}"])

    def tap_many(self, points: list[tuple[int, int]], gap_ms: int = 120) -> float:
        cmds = []
        for i, (x, y) in enumerate(points):
            if i:
                cmds.append(f"sleep {gap_ms / 1000:.3f}")
            cmds.append(f"input tap {int(x)} {int(y)}")
        return self.shell_batch(cmds)

    def swipe(self, x1: int, y1: int, x2: int, y2: int, ms: int = 300) -> float:
        return self.shell_batch([f"input swipe {int(x1)} {int(y1)} {int(x2)} {int(y2)} {int(ms)}"])

    def long_press(self, x: int, y: int, ms: int = 800) -> float:
        return self.shell_batch([f"input swipe {int(x)} {int(y)} {int(x)} {int(y)} {int(ms)}"])

    def deploy(
        self,
        from_xy: tuple[int, int],
        to_xy: tuple[int, int],
        facing: str | tuple[int, int] = "right",
        drag_ms: int = 700,
        face_ms: int = 380,
        gap_ms: int = 250,
    ) -> float:
        """部署一个干员（用户口述的真实手势，2026-12-06）：

        1. 按住底部卡片（或场上已部署的干员）不放；
        2. 拖到目标格，松手 —— 干员落到格子上，此时进入"选朝向"状态；
        3. 再按住这个格子，朝要面对的方向拖出一段，松手 —— 朝向确定，部署完成。

        所以一次部署 = 两次 swipe，中间必须有停顿（gap_ms），不能一次性从卡片直接甩到方向。
        facing 可以是 'left'/'right'/'up'/'down'，也可以直接给 (dx, dy) 偏移量。
        场上已部署的干员要挪位置/换朝向，用同一个函数：from_xy 换成它现在所在格。
        """
        fx, fy = from_xy
        tx, ty = to_xy
        if isinstance(facing, str):
            dx, dy = {
                "right": (90, 0),
                "left": (-90, 0),
                "up": (0, -90),
                "down": (0, 90),
            }[facing]
        else:
            dx, dy = facing
        cmds = [
            f"input swipe {int(fx)} {int(fy)} {int(tx)} {int(ty)} {int(drag_ms)}",
            f"sleep {gap_ms / 1000:.3f}",
            f"input swipe {int(tx)} {int(ty)} {int(tx + dx)} {int(ty + dy)} {int(face_ms)}",
        ]
        return self.shell_batch(cmds)

    def back(self) -> float:
        return self.shell_batch(["input keyevent 4"])

    def key(self, code: int | str) -> float:
        return self.shell_batch([f"input keyevent {code}"])

    def home(self) -> float:
        return self.shell_batch(["input keyevent 3"])

    def text(self, value: str) -> float:
        """往当前有焦点的输入框里打字（房间号/搜索词）。只允许安全字符，避免 shell 注入。"""
        import re

        if not re.fullmatch(r"[0-9A-Za-z_.\- ]{1,64}", value):
            raise ValueError("只允许字母数字和 _ . - 空格，别用它输密码")
        return self.shell_batch(["input text " + value.replace(" ", "%s")])

    # ---------- 便捷 ----------
    def is_arknights(self) -> bool:
        return "com.hypergryph.arknights" in self.shell("pm", "list", "packages")

    def wait_arknights(self, timeout: float = 30) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if "com.hypergryph.arknights" in self.foreground():
                return True
            time.sleep(1)
        return False


if __name__ == "__main__":
    d = Device()
    print("adb:", d.adb)
    print("serial:", d.serial)
    print("size:", d.size())
    rgba, meta = d.capture_raw()
    print("capture:", meta)
    print("foreground:", d.foreground()[:160])
