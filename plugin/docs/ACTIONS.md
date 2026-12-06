# 动作层：把"点屏幕"拆成可复用的积木

> 设计依据：用户原话（m02639）——"把动作模块化，例如放置干员为拿起+滑动+松手，购买为点击，这样只要基础动作都通了，后续加什么动作都会很方便"。

## 一、四层模型

```
意图 intent   place_operator(卡, 格, 朝向)       ← 插件/skill 里说的话
   ↓
动作 action   place / equip / buy / ready        ← core/actions.py，13 个
   ↓
手势 gesture  按下 + 停 + 分步移动 + 抬起         ← core/touch.py，Gesture
   ↓
输入 input    input motionevent DOWN/MOVE/UP     ← 一条 adb shell_batch
```

分层的意义：新需求只写"动作"，不改手势；换模拟器只改"输入"（雷电 → MuMu 已验证这一层可替换）。

## 二、硬规矩（踩过的坑）

1. **"拿起"不能单独存在**：`DOWN` 和 `UP` 必须写进同一次 `shell_batch`。`input motionevent` 的状态不跨进程，分成两条命令下发，游戏只会看到两个孤立事件（这就是"拖不动"的真正原因）。
2. **移动必须分步**：一步 MOVE 到位，游戏只看到瞬移，格子高亮不跟手；`move_to(steps, step_ms)` 默认 14 步 × 55ms。
3. **松手≠落地**：模拟器的部署是"按下→拖到格→松手→甩朝向→松手"，所以 `place` 是两段手势拼起来的。
4. **坐标只从 `core/calib.json` 读**：`ctx.xy(名字)` / `ctx.tile((col,row))` / `ctx.facing("right", (x,y))`，没标定就报错，绝不猜。

## 三、十三个动作

| 动作 | 形状 | 关键参数 | 干什么 |
|---|---|---|---|
| click | 手势 | `target` | 点一下（`input tap`，最稳） |
| long_press | 手势 | `target`, `hold_ms=800` | 真按住（motionevent） |
| drag | 手势 | `src`, `dst`, `steps=14` | 通用拖拽（按住→走→松手） |
| flick | 手势 | `src`, `dst`, `duration_ms=320` | 快速甩（选朝向） |
| place | 意图 | `src`, `tile`, `facing`, `hold_ms=900` | **干员上场**：拿起→拖到格→松手→甩朝向 |
| equip | 意图 | `item`, `unit` | 装备拖到干员身上 |
| buy | 意图 | `slot` | 买商店第 N 格（点一下 + 必要时确认） |
| sell | 意图 | `src` | 拖到"售出"区 |
| refresh | 意图 | — | 刷新调度中心 |
| level_up | 意图 | — | 升级调度中心 |
| ready | 意图 | `confirm=True` | 准备就绪 + 吃掉确认框 |
| skill | 意图 | `tile` | 点场上干员放技能 |
| type_text | 手势 | `text` | 输入文本（房间号/昵称） |

`python core/cli.py actions` 直接列出实时表（含 atoms 原子清单），改代码后不会和文档脱节。

## 四、手势 DSL（给人写、给 AI 写都行）

```json
{"atoms":[
  {"k":"down","x":960,"y":540},
  {"k":"hold","ms":900},
  {"k":"move_to","x1":960,"y1":540,"x":700,"y":420,"steps":3},
  {"k":"hold","ms":120},
  {"k":"up","x":700,"y":420},
  {"k":"hold","ms":350},
  {"k":"glide","x1":700,"y1":420,"x":760,"y":420,"duration_ms":300}
]}
```

```
python core/cli.py gesture shots\g-place.json --dry   # 只回显脚本，不点屏幕
python core/cli.py gesture shots\g-place.json         # 真跑
```

可用 `k`：`down / up / move / move_to / glide / hold / tap / click / wait`。
`move_to` 需要 `x1,y1,x,y`；`glide` 额外要 `duration_ms`；`hold` 用 `ms`。

## 五、决策清单（更高一层）

`examples/plan-sample.json` 是"一次回合怎么做"的清单，`act` 顺序执行：

```
python core/cli.py act examples/plan-sample.json --dry    # 预演：每步回显 ok/error
python core/cli.py act examples/plan-sample.json          # 真跑
```

`--dry` 会逐条报"缺哪个标定键"，所以**标定清单是自解释的**：

```
tap screens.room.准备 → 没标定也没给坐标
buy slot 0           → 商店槽位 0 未标定（已标 0 个）
card 1               → 干员卡 1 未标定（已标 0 张）
skill [4,2]          → 战场四角没标定（field.corners.left/top/right/bottom）
```

## 六、加新动作的步骤

1. `core/actions.py` 里写一个 `@action("名字", help=..., params={...})` 的函数，签名第一个参数是 `ctx: Ctx`，返回 `Gesture`。
2. 坐标一律走 `ctx.xy / ctx.tile / ctx.facing`。
3. `core/cli.py` 的 `cmd_act` 里把清单里的 `op` 映射过去（或在插件里直接调 `actions.build`）。
4. `--dry` 跑一遍，确认脚本段数合理，再真跑。

不用碰 `touch.py`——除非要加新的**原子**（比如双指、按压带力度）。
