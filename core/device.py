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

from . import touch

import numpy as np

CREATE_NO_WINDOW = 0x08000000


def find_adb() -> str:
    env = os.environ.get("ARK_ADB")
    if env and Path(env).exists():
        return env
    # MuMu 12 优先（雷电14 拖拽注入无效，已弃用，见 docs/MUMU.md）
    mumu_root = Path(r"D:\Program Files\Netease\MuMu")
    if mumu_root.exists():
        for pat in ("nx_device/*/shell/adb.exe", "nx_main/adb.exe"):
            for cand in sorted(mumu_root.glob(pat), reverse=True):
                if cand.exists():
                    return str(cand)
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
        # MuMu 12 默认没在 adb devices 列表里，先 connect 16384
        for ep in ("127.0.0.1:16384",):
            subprocess.run(
                [self.adb, "connect", ep],
                capture_output=True, timeout=20, creationflags=CREATE_NO_WINDOW,
            )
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
                "没有可用设备。先启动 MuMu 12，再跑 tools/bootstrap.ps1。adb: " + self.adb
            )
        # 优先本机回环（模拟器）
        devs.sort(key=lambda s: (0 if s.startswith("127.0.0.1") else 1, s))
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
        """截一张 PNG。

        **不要用 subprocess.run**：它内部走 communicate()，adb.exe 生成的子进程会继承
        管道句柄，一旦 adbd 卡住，communicate 会在 timeout 之后仍旧永久阻塞
        （实测 autoplay 整个卡死在 subprocess.run，看门狗栈是 threading.join）。
        这里用 Popen + wait(timeout) + kill，全程不读管道。
        """
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        cmd = [self.adb] + (["-s", self.serial] if self.serial else []) + \
              ["exec-out", "screencap", "-p"]
        last = None
        for _ in range(2):
            fh = open(p, "wb")
            try:
                proc = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.DEVNULL,
                                        creationflags=CREATE_NO_WINDOW)
                try:
                    rc = proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        pass
                    last = TimeoutError("screencap 超时")
                    rc = -1
            finally:
                fh.close()
            if rc == 0 and p.exists() and p.stat().st_size > 20000:
                return p
            time.sleep(0.8)
        if last is not None:
            raise last
        raise RuntimeError(f"截图失败：{p}")

    def size(self) -> tuple[int, int]:
        """画面实际宽高：以帧缓冲为准（横屏游戏下 wm size 报的是竖屏物理尺寸）。"""
        if getattr(self, "_size", None):
            return self._size
        r = self._run(["exec-out", "screencap"], timeout=30)
        data = r.stdout
        if len(data) >= 8:
            w, h = struct.unpack("<II", data[:8])
            if w and h:
                self._size = (int(w), int(h))
                return self._size
        out = self.shell("wm", "size")
        # Physical size: 1920x1080
        for token in str(out).replace(":", " ").split():
            if "x" in token and token.replace("x", "").isdigit():
                w, h = token.split("x")
                self._size = (int(w), int(h))
                return self._size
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
        """原地长按：委托 core/touch.py，用 motionevent 真按住（MuMu 上已验证）。"""
        return touch.long_press_gesture(int(x), int(y), int(ms)).execute(self)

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
        self.drag(fx, fy, tx, ty, hold_ms=max(200, drag_ms // 3), steps=12)
        time.sleep(gap_ms / 1000)
        self.drag(tx, ty, tx + dx, ty + dy, hold_ms=max(150, face_ms // 3), steps=6)

    def gesture(self, g) -> float:
        """执行 core/touch.py 造的任意手势脚本。"""
        return g.execute(self)

    def drag(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        hold_ms: int = 250,
        steps: int = 12,
        step_ms: int = 35,
    ) -> float:
        """真正的拖拽：按住(hold_ms) → 分步 MOVE → 抬起。

        为什么不用 `input swipe`：明日方舟的布阵只认"按住一会儿再拖"的手势，
        swipe 一按下就滑，落点会被当成划屏丢掉（实测第一次部署失败，干员留在整备区）。
        全序列拼成一条 shell，只跑一次 adb（省掉十几次进程启动）。
        """
        return touch.drag_gesture(
            int(x1),
            int(y1),
            int(x2),
            int(y2),
            hold_ms=hold_ms,
            steps=steps,
            step_ms=step_ms,
        ).execute(self)

    def place_unit(
        self,
        unit_xy: tuple[int, int],
        tile_xy: tuple[int, int],
        facing_xy: tuple[int, int] | None = None,
        hold_ms: int = 1300,
        settle_ms: int = 900,
        drag_ms: int = 1200,
        face_ms: int = 600,
    ) -> None:
        """把整备区里的干员拖上战场（2026-12-06 实测通过的手势，别改顺序）：

        1. 在整备区的干员身上 **按住不放 ~1.3s** —— 游戏进入拖拽视图：
           地图会**放大**、左侧弹出干员面板、右下出现"拖拽至此售出"。
           因为放大，这一刻之后的坐标和放大前不是同一套，必须重新看屏幕取点。
        2. 按住不放、一路 MOVE 到目标格（会有绿色高亮表示可放），UP 松手。
        3. 松手后出现朝向菱形：再从**格子中心**按住，朝要面对的方向拖一小段、松手。

        facing_xy 就是第 3 步拖到的屏幕位置（放大后的坐标）。
        """
        ux, uy = unit_xy
        tx, ty = tile_xy
        self.drag_dd(ux, uy, tx, ty, ms=drag_ms)
        time.sleep(settle_ms / 1000)
        if facing_xy:
            fx, fy = facing_xy
            self.drag_dd(tx, ty, fx, fy, ms=face_ms)
            time.sleep(settle_ms / 1000)

    def drag_dd(self, x1: int, y1: int, x2: int, y2: int, ms: int = 1200) -> float:
        """用 `input draganddrop` 做拖拽——2026-12-06 在 MuMu 上实测**唯一稳定可用**的拖拽通道。

        为什么必须带时长（这是踩了很久的坑）：
        - `input draganddrop x1 y1 x2 y2` 不带时长时默认 0ms，全部事件一瞬间发完，
          游戏只会当成"点了一下"，整备区干员纹丝不动；
        - 带上 1000~1500ms 后，走的是 InputManager 注入（和 MaaTouch 同一条路），
          模拟器自己的输入管道吞不掉。实测两次部署成功（夏栎、摆渡人），含朝向设定。
        - 对比：sendevent/evdev 手搓（`ik.py`、`touch.py`）、`input swipe`、
          `input motionevent`、宿主 SendInput 在 MuMu 上都不可靠或完全无效。
        """
        t0 = time.time()
        self.shell(f"input draganddrop {int(x1)} {int(y1)} {int(x2)} {int(y2)} {int(ms)}")
        return time.time() - t0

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
