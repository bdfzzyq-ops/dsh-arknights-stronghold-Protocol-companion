"""动作层：把「玩家意图」翻译成 core/touch.py 的手势脚本。

分层（自上而下）：
    意图   买这个干员 / 把他放到 (3,2) 朝上 / 把这件装备给他
    动作   buy / place / equip / sell / refresh / ready …      ← 本文件
    手势   down + hold + move… + up（一次 shell 执行）          ← core/touch.py
    输入   adb `input motionevent`                              ← adb

关键约定（踩过的坑，别改）：
1. **「拿起」不是一个独立动作**。按住手指不能抬，抬起就等于点击。
   所以 拿→拖→放 必须是**一段**手势，`place()` 负责把它们串起来。
2. 落位后游戏会放大战场并要求选朝向，所以要再补一段 `flick()`；
   而且放大前后是两套坐标，朝向目标点必须用放大后重新取的坐标。
3. 每个动作都能只造脚本不执行（`build`），方便 --dry 预览和逐帧验证。

新增动作只要写一个 `@action(...)` 函数返回 `Gesture`，CLI / 决策计划 / 自检脚本都能直接用。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from . import grid
from .touch import Gesture, drag_gesture, long_press_gesture, tap_gesture

FACING_VECTORS = {
    "right": (95, 0),
    "left": (-95, 0),
    "up": (0, -95),
    "down": (0, 95),
}


# ---------------------------------------------------------------- 上下文
@dataclass
class Ctx:
    """动作执行上下文：一个设备 + 一份标定。"""

    dev: object
    calib: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.calib:
            self.calib = grid.load()

    # --- 坐标解析 ---
    def xy(self, target) -> tuple[int, int]:
        """接受三种写法：'1150,900' / (x, y) / 'screens.battle.准备就绪'（calib 点号路径）。"""
        if isinstance(target, str) and "," in target:
            a, b = target.split(",", 1)
            return int(float(a)), int(float(b))
        if isinstance(target, (tuple, list)) and len(target) == 2:
            return int(target[0]), int(target[1])
        if isinstance(target, str):
            pt = grid.resolve_xy(self.calib, target)
            if pt is None:
                raise KeyError(f"没标定也没给坐标：{target}（见 docs/CALIBRATION.md）")
            return pt
        raise TypeError(f"看不懂的目标：{target!r}")

    def tile(self, pos) -> tuple[int, int]:
        """(col,row) → 屏幕坐标；也接受 '3,2' 或已是像素的 (x,y)（>20 视为像素）。"""
        if isinstance(pos, str):
            c, r = pos.split(",")
            return grid.tile_center(self.calib, float(c), float(r))
        c, r = pos
        if c > 20 or r > 20:  # 明显是像素
            return int(c), int(r)
        return grid.tile_center(self.calib, float(c), float(r))

    def facing(self, name: str, origin: tuple[int, int] | None = None) -> tuple[int, int]:
        if isinstance(name, (tuple, list)):
            return int(name[0]), int(name[1])
        dx, dy = FACING_VECTORS[name]
        ox, oy = origin or (0, 0)
        return ox + dx, oy + dy

    def send(self, g: Gesture) -> float:
        return g.execute(self.dev)


# ---------------------------------------------------------------- 注册表
ACTIONS: dict[str, dict] = {}


def action(name: str, *, help: str, params: dict[str, str] | None = None):
    def deco(fn: Callable[..., Gesture]):
        ACTIONS[name] = {"fn": fn, "help": help, "params": params or {}}
        return fn

    return deco


# ---------------------------------------------------------------- 原子动作
@action("click", help="点一下（按下 80ms 抬起）", params={"target": "坐标或 calib 点号路径"})
def build_click(ctx: Ctx, target, hold_ms: int = 80) -> Gesture:
    x, y = ctx.xy(target)
    return tap_gesture(x, y, hold_ms)


@action("long_press", help="原地长按（进拖拽态之前的那一下）", params={"target": "坐标", "ms": "按住毫秒"})
def build_long_press(ctx: Ctx, target, ms: int = 800) -> Gesture:
    x, y = ctx.xy(target)
    return long_press_gesture(x, y, ms)


@action(
    "drag",
    help="按住 → 分步移动 → 抬起（通用拖拽：装备给干员、卖卡、换位）",
    params={"src": "起点", "dst": "终点", "hold_ms": "按多久开始拖", "steps": "分几步走"},
)
def build_drag(ctx: Ctx, src, dst, hold_ms: int = 250, steps: int = 12, step_ms: int = 35) -> Gesture:
    x1, y1 = ctx.xy(src)
    x2, y2 = ctx.xy(dst)
    return drag_gesture(x1, y1, x2, y2, hold_ms=hold_ms, steps=steps, step_ms=step_ms)


@action(
    "flick",
    help="快速甩一小段（选朝向用；比 drag 快，游戏才认作甩方向）",
    params={"src": "起点", "dst": "终点", "duration_ms": "总时长"},
)
def build_flick(ctx: Ctx, src, dst, duration_ms: int = 320, step_ms: int = 35) -> Gesture:
    x1, y1 = ctx.xy(src)
    x2, y2 = ctx.xy(dst)
    g = Gesture(note=f"flick {x1},{y1}->{x2},{y2}")
    g.touch_down(x1, y1).hold(120).glide(x1, y1, x2, y2, duration_ms, step_ms).touch_up(x2, y2)
    return g


# ---------------------------------------------------------------- 语义动作
@action(
    "place",
    help="把干员放到格子上（拿起→拖→松手→选朝向），整备区/场上换位都用它",
    params={
        "src": "干员当前所在屏幕点（卡片或已部署格子）",
        "tile": "(col,row) 或像素",
        "facing": "朝向 up/down/left/right 或放大后的坐标",
        "hold_ms": "拿起前按住多久（默认 900，放大战场）",
    },
)
def build_place(
    ctx: Ctx,
    src,
    tile,
    facing: str | tuple[int, int] | None = None,
    hold_ms: int = 900,
    steps: int = 14,
    step_ms: int = 55,
    settle_ms: int = 700,
    face_ms: int = 320,
) -> Gesture:
    ux, uy = ctx.xy(src)
    tx, ty = ctx.tile(tile)
    g = Gesture(note=f"place {ux},{uy}->{tx},{ty} facing={facing}")
    g.touch_down(ux, uy).hold(hold_ms).move_to(ux, uy, tx, ty, steps, step_ms).touch_up(tx, ty)
    if facing:
        g.wait(settle_ms)
        fx, fy = ctx.facing(facing, (tx, ty))
        g.touch_down(tx, ty).hold(120).glide(tx, ty, fx, fy, face_ms).touch_up(fx, fy)
    return g


@action(
    "equip",
    help="把装备从整备区拖到干员身上",
    params={"item": "装备所在点", "unit": "干员所在点", "hold_ms": "拿起按住毫秒"},
)
def build_equip(ctx: Ctx, item, unit, hold_ms: int = 250, steps: int = 10) -> Gesture:
    ix, iy = ctx.xy(item)
    ux, uy = ctx.xy(unit)
    return drag_gesture(ix, iy, ux, uy, hold_ms=hold_ms, steps=steps)


@action(
    "buy",
    help="买商店里一张卡（点卡 → 点确认购买）",
    params={"slot": "卡片位置或 shop.slots.N", "confirm": "确认按钮（默认 screens.battle.确认购买）"},
)
def build_buy(ctx: Ctx, slot, confirm="screens.battle.确认购买", gap_ms: int = 260) -> Gesture:
    sx, sy = ctx.xy(slot)
    g = Gesture(note=f"buy {sx},{sy}")
    g.tap(sx, sy).wait(gap_ms)
    if confirm:
        cx, cy = ctx.xy(confirm)
        g.tap(cx, cy)
    return g


@action("sell", help="把卡/装备拖到出售区", params={"src": "起点", "zone": "出售区（默认 screens.battle.出售区）"})
def build_sell(ctx: Ctx, src, zone="screens.battle.出售区", hold_ms: int = 300, steps: int = 10) -> Gesture:
    x1, y1 = ctx.xy(src)
    x2, y2 = ctx.xy(zone)
    return drag_gesture(x1, y1, x2, y2, hold_ms=hold_ms, steps=steps)


@action("refresh", help="刷新商店", params={"target": "默认 screens.battle.刷新"})
def build_refresh(ctx: Ctx, target="screens.battle.刷新") -> Gesture:
    x, y = ctx.xy(target)
    return tap_gesture(x, y)


@action("level_up", help="升级调度中心", params={"target": "默认 screens.battle.升级"})
def build_level_up(ctx: Ctx, target="screens.battle.升级") -> Gesture:
    x, y = ctx.xy(target)
    return tap_gesture(x, y)


@action("ready", help="准备就绪（可能弹确认框，用 confirm=True 连点）", params={"confirm": "是否补一下确认"})
def build_ready(ctx: Ctx, target="screens.battle.准备就绪", confirm=False, gap_ms: int = 500) -> Gesture:
    x, y = ctx.xy(target)
    g = Gesture(note="ready").tap(x, y)
    if confirm:
        g.wait(gap_ms)
        cx, cy = ctx.xy("screens.dialog.confirm")
        g.tap(cx, cy)
    return g


@action("skill", help="对格子上的干员放技能", params={"tile": "(col,row)"})
def build_skill(ctx: Ctx, tile) -> Gesture:
    tx, ty = ctx.tile(tile)
    return tap_gesture(tx, ty)


@action("type_text", help="往焦点输入框打字（房间号/搜索）", params={"value": "只允许字母数字 _ . - 空格"})
def build_type(ctx: Ctx, value: str) -> Gesture:
    safe = "".join(ch if ch.isalnum() or ch in "_.- " else "" for ch in value)[:64]
    return Gesture(note=f"type {safe!r}", ops=["input text " + safe.replace(" ", "%s")])


# ---------------------------------------------------------------- 入口
def build(op: str, ctx: Ctx, **kw) -> Gesture:
    if op not in ACTIONS:
        raise KeyError(f"没有这个动作：{op}；可用：{', '.join(sorted(ACTIONS))}")
    return ACTIONS[op]["fn"](ctx, **kw)


def run(op: str, ctx: Ctx, **kw) -> float:
    return ctx.send(build(op, ctx, **kw))


def catalog() -> list[dict]:
    return [
        {"name": n, "help": v["help"], "params": v["params"]}
        for n, v in sorted(ACTIONS.items())
    ]
