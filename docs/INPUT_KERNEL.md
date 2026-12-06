# 通用输入内核（Input Kernel）设计说明

> 目的：把「在模拟器/真机里可靠地按下、拖动、抬起」做成一个与游戏无关的通用能力。
> 上层（明日方舟、任何 Unity/原生 App）只发**语义手势**，不关心怎么落到设备上。
> 本文是给实现方（DeepSeek/任意编码模型）的施工图：照着写，不依赖图像识别。

---

## 0. 一句话结论

模拟器游戏拿不到「拖拽」，几乎都不是坐标问题，而是**注入通道**的问题：
`adb shell input tap/swipe` 是框架层一次性事件，**没有"按住不放"这个状态**；
`/dev/input/eventN` 是内核层，能表达完整触点生命周期，但**必须单进程、单 fd、连续心跳**。
所以内核要做的事就一件：**把一个手势编译成"一段持续的、等距的触点事件流"，用一条命令行跑完。**

---

## 1. 分层

```
┌───────────────────────────────────────────────┐
│ 5 应用层   board/planner：把"放谁到哪、朝哪"变成语义动作 │
├───────────────────────────────────────────────┤
│ 4 动作层   buy/place/refresh/ready/sell…（与游戏绑定）  │
├───────────────────────────────────────────────┤
│ 3 手势层   tap / long_press / drag / drag_path / flick │
├───────────────────────────────────────────────┤
│ 2 通道层   Transport：evdev 注入器（本内核核心）        │
├───────────────────────────────────────────────┤
│ 1 设备层   adb / 序列号 / root / 坐标映射              │
└───────────────────────────────────────────────┘
```

约束（硬性）：

1. 2 层以下**不许出现任何游戏名词**。
2. 3 层以下**不许出现任何图像/像素判断**（要"看"，走第 6 节的语义观测，不走 CV）。
3. 4 层以上的每个动作，都必须能被 3 层单独复现（可回归、可录制）。

---

## 2. 通道层：为什么必须这么写

### 2.1 三条通道的能力对照

| 通道 | 按下 | 移动 | 抬起 | 按住不放 | 结论 |
|---|---|---|---|---|---|
| `input tap x y` | ✔ | ✘ | ✔ | ✘ | 只能点 |
| `input swipe x1 y1 x2 y2 d` | ✔ | ✔ | ✔ | ✘（无中段停顿） | 滑动可用，抓取不可用 |
| `sendevent /dev/input/eventN` | ✔ | ✔ | ✔ | ✔ | **唯一能表达完整生命周期** |

### 2.2 evdev 事件的正确写法（协议 B）

真机/模拟器的多点触控设备（`getevent -pl` 里带 `ABS_MT_*` 的那个）用**协议 B**：
同一时刻只有一个 `SLOT` 活跃，位置按 slot 保存。

一条完整手势的最小序列：

```
# 按下（slot 1 只是举例，跟真机保持一致即可）
EV_ABS ABS_MT_SLOT         1
EV_ABS ABS_MT_TRACKING_ID  1          # 新触点必须给一个新的非 -1 值
EV_ABS ABS_MT_POSITION_X   x_dev
EV_ABS ABS_MT_POSITION_Y   y_dev
EV_SYN SYN_REPORT          0

# 移动（每次只改一个轴，各跟一个 SYN；这是真机驱动的常见输出）
EV_ABS ABS_MT_POSITION_Y   y_dev'
EV_SYN SYN_REPORT          0
EV_ABS ABS_MT_POSITION_X   x_dev'
EV_SYN SYN_REPORT          0

# 抬起
EV_ABS ABS_MT_POSITION_X   x_dev'
EV_ABS ABS_MT_POSITION_Y   y_dev'
EV_SYN SYN_REPORT          0
EV_ABS ABS_MT_TRACKING_ID  -1         # 0xFFFFFFFF
EV_SYN SYN_REPORT          0
```

**不要发** `BTN_TOUCH` / `BTN_TOOL_FINGER`：真机流里没有，发了反而会让 InputReader 走另一条判定分支。
（实测小米/MuMu 触摸板：全程只有 `ABS_MT_*` + `SYN_REPORT`。）

### 2.3 单进程、单 fd：这是最容易被忽略的死因

`adb shell sendevent ...` **每条事件起一个进程**，开-写-关设备文件。
内核 InputReader 侧看到的是"设备反复 open/close"，两次事件之间一旦有几十毫秒空档，
手势会被判定为**已结束**，后续 MOVE 就变成了"新的一次悬空移动"——游戏自然收不到"拖拽中"。

正确做法：**整条手势编译成一段 shell 脚本，只 open 一次**，用重定向持有 fd：

```sh
exec 3>/dev/input/event4
printf '\x00...' >&3      # 一个 24 字节的 struct input_event
sleep 0.004
printf '\x00...' >&3
...
exec 3>&-
```

> 24 字节 = `struct timeval{int64 tv_sec; int64 tv_usec}` + `uint16 type` + `uint16 code` + `int32 value`
> 打包格式：`struct.pack('<qqHHi', 0, 0, type, code, value)`，time 全填 0，内核会自己补。

### 2.4 心跳：拖拽期间手指"不能静止"

很多引擎把"位置长时间不变"当作触摸结束（或降级为长按）。
所以 `hold(ms)` **不能靠 sleep 实现**，必须在这段时间里每 8ms 发一次 ±1px 的微动：

```
hold(500ms) ⇒ 62 次 (x+(-1)^i, y+(-1)^(i+1)) 的 MOVE
```

这既是"按住"，也顺便满足了 2.3 的连续性要求。

### 2.5 坐标映射：别猜，用实验标定

设备坐标系与屏幕坐标系**不保证同向**。真机触摸板常见三种：
`(x,y)`、`(y,x)`（转置）、`(1080-y, x)`（转置+翻转）。

标定方法（自动、无需人眼）：

1. 在**系统设置**里打开一个可滚动列表（`adb shell am start -a android.settings.SETTINGS`）；
2. 用 `uiautomator dump` 拿到列表里某行的 `bounds`（语义，不是像素）；
3. 用候选映射发一次 `tap` 到该行中心；
4. dump 后看该行是否进入"选中/详情"页（文本变化即可判定）。

4 个候选映射里必有一个命中；命中后用同样办法再验一次 `drag`（列表应滚动，dump 文本集合变化）。
**这就是"通用标定"，不依赖任何游戏。**

---

## 3. 手势层 API（给上层用）

```python
Gesture = list[Op]
Op = Down(x, y) | Move(x, y) | MoveRel(dx, dy) | Hold(ms) | Up(x, y)
```

组合手势：

| 名字 | 语义 | 编译结果 |
|---|---|---|
| `tap(x,y)` | 点 | Down → Hold(40) → Up |
| `long_press(x,y,ms)` | 长按 | Down → Hold(ms) → Up |
| `drag(a,b,ms,curve)` | 按住拖 | Down(a) → Hold(120) → Move×n(等时 8~16ms) → Hold(80) → Up(b) |
| `drag_path(pts,ms)` | 路径拖 | 同上，多点折线 |
| `flick(a,b,ms)` | 甩 | Down → Move×(6~10) 全速 → Up |

关键默认值（都是从真实手操流里量出来的，不要随意改）：

- 事件间隔 **8ms**（真机 4~8ms）；
- `Down` 之后至少 **80ms** 再发第一个 `Move`（给引擎识别"按到了"的时间）；
- 落点前 **Hold(80~150ms)** 再 `Up`（给引擎结算目标格）；
- `drag` 的路径点间距 ≤ **12px**（超过会被当成"跳变"）。

---

## 4. 编译产物与执行

```python
def compile(gesture, dev="/dev/input/event4") -> str:
    """把手势编译成一段 self-contained shell 脚本（单 fd + 心跳）。"""
```

执行：

```python
def run(gesture, serial=None):
    script = compile(gesture)
    push(script, "/data/local/tmp/ik_gesture.sh")
    adb("-s", serial, "shell", "sh", "/data/local/tmp/ik_gesture.sh")
```

**一次手势 = 一次 `adb shell` = 一个进程 = 一个 fd。** 这是全部要点。

---

## 5. 自检（没有它，后面全是玄学）

```
ik selftest
  1) 设备发现：列出所有带 ABS_MT_POSITION_X 的设备，选面积最大的
  2) 映射标定：见 2.5，输出 screen→dev 的 4 参数 (sx, ox, sy, oy, swap, flip)
  3) 点击自检：设置页点开"关于手机"，dump 出现新文本 → PASS
  4) 拖拽自检：设置列表 drag 300px，dump 文本集合改变 → PASS
  5) 心跳自检：hold(800) 期间用 getevent 旁观，事件间隔中位数 < 12ms → PASS
```

任一项 FAIL 就不许进入游戏逻辑，直接报"通道不可用"。

---

## 6. 语义观测（替代 CV 的通用做法）

游戏是 Unity，没有 a11y 树，但仍有两层可用的"非像素"信息：

1. **引擎层**：Android 上 Unity 的窗口仍是 `SurfaceView`，但可以用
   `dumpsys SurfaceFlinger --list` / `uiautomator dump` 拿到**窗口与控件边界**（如"按钮区"），
   用于"我在哪个界面"的粗判。
2. **应用层状态**：优先从游戏自身暴露的数据取（存档文件、日志、调试端点）。
   拿不到时，只允许取**离散状态枚举**（用模板哈希判等），不允许做几何/颜色推理。

> 这条是给"不要 CV"的硬约束：**允许判等，不允许理解像素**。

---

## 7. 动作层（以明日方舟·卫戍协议为例，证明通用性）

动作层只做"参数化封装"，不含任何注入细节：

```python
place(unit_slot, cell, facing=None)
  = drag(bench_pos(unit_slot) → cell_center(cell), 900ms)
  + (if facing) drag(cell_center → cell_center + 60px[dir], 260ms)
```

需要的标定量（一次采集，长期复用）：

| 键 | 含义 |
|---|---|
| `field.corners.{left,top,right,bottom}` | 棋盘 4 个角格中心 |
| `field.cols/rows` | 列数/行数 |
| `shop.slots[]` | 商店 5 个卡位中心 |
| `bench.slots[]` | 整备区槽位中心 |
| `facing.{up,right,down,left}` | 朝向拖拽终点相对偏移 |
| `btn.{ready,refresh,freeze,level_up}` | 按钮中心 |

棋盘坐标换算（通用仿射，不解像素）：

```
u = (right - left) / (cols - 1)
v = (bottom - top) / (rows - 1)
center(col,row) = left + u*col + v*row
```

---

## 8. 已知坑（都是实测踩过的）

| 现象 | 根因 | 对策 |
|---|---|---|
| tap 有效，drag 完全无反应 | 每条事件一个进程，fd 反复开关 | 2.3 单 fd 脚本 |
| drag 变成了"地图平移" | DOWN 落点不在目标控件上（坐标映射错/布局漂移） | 2.5 自动标定 + 语义定位 |
| 偶发点到隔壁按钮 | 坐标映射猜错（转置/翻转） | 同上，必须实验标定 |
| 拖到一半就断 | 缺 2.4 心跳 | hold 发微动 |
| 快速拖被判成点击 | 路径点太疏 | 间距 ≤12px，间隔 8ms |
| 宿主 `SendInput` 无效 | 模拟器用 Raw Input/自有钩子，不吃合成鼠标 | 走设备内注入，不走宿主 |

---

## 9. 目录与接口（给实现方）

```
core/
  input/
    device.py      # 设备发现、adb 封装、root 检查
    transport.py   # compile(gesture) -> shell script; run(gesture)
    gestures.py    # tap/long_press/drag/drag_path/flick 的组合器
    calibrate.py   # 2.5 的自动标定 + 持久化
    selftest.py    # 第 5 节
  board/
    grid.py        # 4 角格 → 任意格中心（仿射）
    model.py       # 战场状态（费用/冷却/占位）
  actions/
    arknights.py   # place/buy/refresh/...（第 7 节）
```

对外只暴露 5 个函数：

```python
transport.run(gesture)          # 手势
gestures.drag(a, b, ms=900)     # 语义手势
calibrate.ensure()              # 幂等标定
selftest.run()                  # 通道体检
actions.place(unit, cell, face) # 业务动作
```

---

## 10. 验收标准

1. `ik selftest` 五项全 PASS；
2. 对任意滚动列表连续 `drag` 10 次，10 次都发生滚动（无一次被吞）；
3. 对手柄式按钮 `long_press(1200ms)` 10 次，10 次都触发长按（无一次变成点击）；
4. 同一手势重放 20 次，落点像素离散度 ≤ 3px；
5. 全程不依赖图像识别，不依赖宿主鼠标注入。

---

## 2026-12-06 实测结论（MuMu 12 / 1920x1080 / 明日方舟 卫戍协议）

| 通道 | 点击 | 拖拽（部署干员） | 备注 |
|---|---|---|---|
| db shell input tap | ✅ 稳定 | ✗ | 只发一次性点击 |
| db shell input swipe | — | ✗ | 按下即滑，落点被当划屏丢弃 |
| db shell input motionevent 链 | 偶尔 | ✗ | 事件被吞 |
| sendevent / evdev（core/ik.py、core/touch.py） | 偶尔 | ✗（仅偶发成功一次） | MuMu 自有输入管道会截走；缺 ABS_MT_PRESSURE 时更差 |
| 宿主 Win32 SendInput/mouse_event | ✗ | ✗ | MuMu 走 Raw Input，合成鼠标不被识别 |
| **db shell input draganddrop x1 y1 x2 y2 <ms>** | — | **✅ 稳定** | **必须带时长**，1000~1500ms 最佳 |

### 为什么 draganddrop 之前"没用"
input draganddrop 的 duration 默认 0：所有 MotionEvent 在 1ms 内发完，引擎只当一次点击。
补上 1200ms 后走的是 Android **InputManager 注入**（与 MaaTouch 同一条路），
绕开模拟器自己的输入管道，因此稳。

### 标准部署流程（已封装）
1. 点卡 → 再点一次卡 = 确认购买（花费扣除，干员出现在整备区）。
2. Device.drag_dd(精灵, 目标格, ms=1200) → 进入放置态（绿格 + 白框攻击范围 + 「点击取消」）。
3. Device.drag_dd(目标格, 目标格右侧, ms=600) → 设朝向并落子。
4. 校验：剩余可放置角色 减 1，盟约计数（如「协防干员」）加 1。

一键脚本：python tools/place_once.py --card X Y --tile X Y --facing 150
（内部用暗像素质心自动定位整备区精灵，避免布局漂移导致点空。）
