"""手的最底层：把一串输入攒成**一次** adb shell 执行。

为什么非要一次执行：
    adb 每次 `shell input motionevent ...` 都是一个独立进程，DOWN 结束进程就没了，
    下一次 MOVE 在系统看来是「没有按下过的手指在移动」，游戏收不到"按住"。
    所以所有手势都必须 DOWN → hold → MOVE... → UP 拼成同一条 shell 命令。

设计：
    g = Gesture().down(x, y).hold(900).move_to(tx, ty, steps=14).up(tx, ty)
    g.execute(dev)          # 真的发出去，返回毫秒数
    g.script()              # 列表[str]，可存盘/比对/重放

    原子动作只有 4 个：touch_down / hold / move / touch_up
    （外加 tap = down+hold+up 的糖）。上层语义动作见 core/actions.py。
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG_PATH = ROOT / "logs" / "actions.jsonl"

# ---------- 输入后端 ----------
# MuMu/雷电上 input motionevent 的 DOWN..UP 串被游戏丢掉（只认 input tap），
# 于是改成直接写 /dev/input/event*：内核层注入，游戏当真人手指处理。
# 实测 MuMu12(Android15)：/dev/input/event4 = "Xiaomi Touchscreen"，
# 轴是竖屏的（X 0..1080 / Y 0..1920），屏幕 1920x1080 需要转置：
#   orient A: dev_x = screen_y, dev_y = screen_x
# 协议照抄真实流：纯 type-B MT，绝不发 BTN_TOUCH（发了就退化成"鼠标点击"）。
EVDEV = {"enabled": True, "device": "/dev/input/event4", "orient": "A"}
_ORIENTS = {
    "A": lambda x, y: (y, x),
    "B": lambda x, y: (1080 - y, x),
    "C": lambda x, y: (y, 1920 - x),
    "D": lambda x, y: (1080 - y, 1920 - x),
}


def configure_evdev(device: str | None = None, enabled: bool | None = None,
                    orient: str | None = None) -> dict:
    """切换输入后端/设备（标定阶段用）。"""
    if device:
        EVDEV["device"] = device
    if enabled is not None:
        EVDEV["enabled"] = bool(enabled)
    if orient:
        if orient not in _ORIENTS:
            raise ValueError(f"orient 只能是 {sorted(_ORIENTS)}")
        EVDEV["orient"] = orient
    return dict(EVDEV)


def _ev(kind: int, code: int, value: int) -> str:
    return f"sendevent {EVDEV['device']} {kind} {code} {value}"


def _dev_xy(x: int, y: int) -> tuple[int, int]:
    return _ORIENTS[EVDEV["orient"]](int(x), int(y))


@dataclass
class Gesture:
    """一段手势脚本。不可变语义：每个方法返回 self，方便链式。"""

    ops: list[str] = field(default_factory=list)
    note: str = ""
    meta: dict = field(default_factory=dict)

    # ---------- 四个原子 ----------
    def touch_down(self, x: int, y: int) -> "Gesture":
        if EVDEV["enabled"]:
            dx, dy = _dev_xy(x, y)
            self.ops += [_ev(3, 47, 1), _ev(3, 57, 1), _ev(3, 53, dx), _ev(3, 54, dy),
                         _ev(0, 0, 0)]
        else:
            self.ops.append(f"input motionevent DOWN {int(x)} {int(y)}")
        return self

    def hold(self, ms: int) -> "Gesture":
        self.ops.append(f"sleep {max(0, ms) / 1000:.3f}")
        return self

    def move(self, x: int, y: int) -> "Gesture":
        if EVDEV["enabled"]:
            dx, dy = _dev_xy(x, y)
            # 真实流是"单轴一条 + SYN"，这里照抄：X 一条 SYN、Y 一条 SYN
            self.ops += [_ev(3, 53, dx), _ev(0, 0, 0), _ev(3, 54, dy), _ev(0, 0, 0)]
        else:
            self.ops.append(f"input motionevent MOVE {int(x)} {int(y)}")
        return self

    def touch_up(self, x: int, y: int) -> "Gesture":
        if EVDEV["enabled"]:
            dx, dy = _dev_xy(x, y)
            self.ops += [_ev(3, 53, dx), _ev(3, 54, dy), _ev(0, 0, 0),
                         _ev(3, 57, -1), _ev(0, 0, 0)]
        else:
            self.ops.append(f"input motionevent UP {int(x)} {int(y)}")
        return self

    # ---------- 组合 ----------
    def tap(self, x: int, y: int, hold_ms: int = 80) -> "Gesture":
        """点击 = 按下 + 微停 + 抬起（motionevent 版，适合嵌进长手势里）。"""
        return self.touch_down(x, y).hold(hold_ms).touch_up(x, y)

    def tap_input(self, x: int, y: int) -> "Gesture":
        """点击的 short-cut：直接用 `input tap`（单条命令，最稳，久经验证）。"""
        self.ops.append(f"input tap {int(x)} {int(y)}")
        return self

    def wait(self, ms: int) -> "Gesture":
        """两次手势之间的停顿（例如部署后等动画）。"""
        self.ops.append(f"sleep {max(0, ms) / 1000:.3f}")
        return self

    def move_to(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        steps: int = 12,
        step_ms: int = 35,
    ) -> "Gesture":
        """从 (x1,y1) 匀速分步走到 (x2,y2)，每步之间停 step_ms。

        为什么必须分步：一步 MOVE 到位，游戏只看到"瞬移"，拖拽高亮不会跟手；
        分步后格子会实时高亮，落点判定也准。
        """
        x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
        steps = max(1, int(steps))
        for i in range(1, steps + 1):
            k = i / steps
            self.move(round(x1 + (x2 - x1) * k), round(y1 + (y2 - y1) * k))
            self.hold(step_ms)
        return self

    def glide(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 400,
        step_ms: int = 40,
    ) -> "Gesture":
        """按**时间**而不是步数走：适合"朝某个方向甩一下"（选朝向）。

        duration_ms 是总时长，内部按 step_ms 切片算出步数和每步位移。
        """
        x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
        steps = max(1, round(duration_ms / max(1, step_ms)))
        return self.move_to(x1, y1, x2, y2, steps=steps, step_ms=step_ms)

    def extend(self, other: "Gesture") -> "Gesture":
        self.ops.extend(other.ops)
        return self

    # ---------- 执行 ----------
    def script(self) -> list[str]:
        return list(self.ops)

    def json(self) -> dict:
        return {"note": self.note, "ops": self.ops, **({"meta": self.meta} if self.meta else {})}

    @classmethod
    def from_json(cls, data: dict | list) -> "Gesture":
        if isinstance(data, list):
            return cls(ops=[str(x) for x in data])
        return cls(
            ops=[str(x) for x in data.get("ops", [])],
            note=data.get("note", ""),
            meta=data.get("meta", {}),
        )

    @classmethod
    def from_atoms(cls, atoms: list[dict]) -> "Gesture":
        """把"原子清单"翻译成一段手势。

        atoms 形如：
          [{"k":"down","x":960,"y":540},{"k":"hold","ms":900},
           {"k":"move_to","x1":960,"y1":540,"x":760,"y":420,"steps":6},
           {"k":"up","x":760,"y":420}]
        支持的 k：down/up/move/move_to/glide/hold/tap/click/wait

        「当前手指位置」会被记住：move_to / glide / up 只给终点就行，
        少了 x1,y1 就从上一步落点接着走——链式写法才不用重复写起点。
        """
        g = cls()
        cur: tuple[int, int] | None = None
        for a in atoms:
            k = str(a.get("k") or a.get("kind") or "").lower()
            if k in ("down", "touch_down"):
                cur = (int(a["x"]), int(a["y"]))
                g.touch_down(*cur)
            elif k in ("up", "touch_up"):
                end = (int(a["x"]), int(a["y"])) if "x" in a and "y" in a else cur
                if end is None:
                    raise ValueError("up 之前既没给坐标，也没有已知的手指位置")
                g.touch_up(*end)
                cur = end
            elif k == "move":
                cur = (int(a["x"]), int(a["y"]))
                g.move(*cur)
            elif k in ("move_to", "drag"):
                src = (int(a["x1"]), int(a["y1"])) if "x1" in a and "y1" in a else cur
                if src is None:
                    raise ValueError("move_to 缺起点，且没有已知的手指位置")
                dst = (int(a["x"]), int(a["y"]))
                g.move_to(*src, *dst, a.get("steps", 12), a.get("step_ms", 35))
                cur = dst
            elif k == "glide":
                src = (int(a["x1"]), int(a["y1"])) if "x1" in a and "y1" in a else cur
                if src is None:
                    raise ValueError("glide 缺起点，且没有已知的手指位置")
                dst = (int(a["x"]), int(a["y"]))
                g.glide(*src, *dst, a.get("duration_ms", 400), a.get("step_ms", 40))
                cur = dst
            elif k in ("hold", "sleep", "wait"):
                g.hold(a.get("ms", a.get("value", 100)))
            elif k in ("tap", "click"):
                cur = (int(a["x"]), int(a["y"]))
                if a.get("hold_ms", 80) <= 150:
                    g.tap_input(*cur)
                else:
                    g.tap(*cur, a["hold_ms"])
            else:
                raise ValueError(f"未知原子: {k}")
        return g

    def execute(self, dev, timeout: int = 60) -> float:
        """一次性下发，返回耗时 ms。空脚本直接返回 0。"""
        if not self.ops:
            return 0.0
        t0 = time.perf_counter()
        # shell_batch 只接受列表；这里直接复用 Device 的实现，保持单一出口
        dev.shell_batch(self.ops)
        ms = (time.perf_counter() - t0) * 1000
        self._log(ms)
        return ms

    def _log(self, ms: float) -> None:
        """所有动作落盘，方便事后比对"人手的动作"和"脚本的动作"。"""
        try:
            LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            rec = {
                "t": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "ms": round(ms, 1),
                "note": self.note,
                "ops": len(self.ops),
                "script": self.ops,
                **({"meta": self.meta} if self.meta else {}),
            }
            with LOG_PATH.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass


# ---------- 便捷构造 ----------

def tap_gesture(x: int, y: int, hold_ms: int = 80) -> Gesture:
    """单击：默认走 `input tap`（最稳）；hold_ms>150 时改用 motionevent 真按住。"""
    if hold_ms <= 150:
        return Gesture(note=f"tap {x},{y}").tap_input(x, y)
    return Gesture(note=f"tap {x},{y} hold={hold_ms}").tap(x, y, hold_ms)


def long_press_gesture(x: int, y: int, hold_ms: int = 800) -> Gesture:
    """长按 = 按下 + 停住 + 原地抬起（不移动）。"""
    return Gesture(note=f"long_press {x},{y} {hold_ms}ms").touch_down(x, y).hold(hold_ms).touch_up(x, y)


def drag_gesture(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    hold_ms: int = 250,
    steps: int = 12,
    step_ms: int = 35,
    release_wait_ms: int = 0,
) -> Gesture:
    """拖拽 = 按住(hold_ms) + 分步移动到目标 + 抬起。"""
    g = Gesture(note=f"drag {x1},{y1}->{x2},{y2} hold={hold_ms} steps={steps}")
    g.touch_down(x1, y1).hold(hold_ms).move_to(x1, y1, x2, y2, steps, step_ms).touch_up(x2, y2)
    if release_wait_ms:
        g.wait(release_wait_ms)
    return g
