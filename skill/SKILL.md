---
name: arknights-coop-pilot
description: 用 ADB 操控雷电模拟器（LDPlayer 14 / Android 14 / 1920x1080）里的明日方舟，陪主账号打「卫戍协议」双人联机。AI 只做语义选择（买谁、换谁、放哪格、朝哪边、什么时候开技能），像素坐标由 calib.json 和 grid.py 固定；账号登录由人工完成，本 skill 不碰账号密码。触发词：卫戍协议、陪玩、明日方舟代打、模拟器点屏幕、arknights pilot。
---

# 明日方舟陪玩（卫戍协议）

## 0. 一句话

**手是死的，脑是活的**：点哪个像素由脚本算，点什么由你（模型）决定。
主账号一个号，DSH 一个号，两边进同一个房间；DSH 这边在模拟器里**人工登录一次，之后不退出**。

## 1. 自举（只在第一次做，之后每次跑第 2 步就够）

```powershell
# 1) 环境：雷电在 D:\leidian\LDPlayer14，adb 已随雷电自带
powershell -ExecutionPolicy Bypass -File .\tools\bootstrap.ps1

# 2) 装依赖（numpy / opencv / pillow）
pip install -r requirements.txt

# 3) 确认手和眼都通：应打印 1920x1080 与 com.hypergryph.arknights
python core\cli.py info

# 4) 确认能看见
python core\cli.py shot --out shots\check.png
```

**注意**：`core\cli.py info` 里 `calib_ready` 为 false 表示坐标还没标（第一次必然如此），
按 `docs/CALIBRATION.md` 标一遍，或者让模型现场标（见第 5 节）。

## 2. 每一回合的循环（核心）

```
① 截屏          python core\cli.py shot --out shots\t.png --scale 0.6
② 看图判断      你（模型）看这张图：这是商店？战场？结算？费用多少？哪个干员能买？
③ 写决策清单    shots\plan.json（schema 见第 4 节）
④ 落地执行      python core\cli.py act shots\plan.json
⑤ 复核          再截一张，确认上一步真的生效（点了没反应就重试一次，两次不行就停）
```

**节奏预算（实测）**：截屏 0.6–0.9s，单次点击 0.14s，一个 `act` 清单 3 步约 1.2s。
所以：一个决策周期 ≈ 2–3 秒。二倍速的关卡会很紧，宁可少操作、不要乱操作。

## 3. 动作原语（只有这些，别的路没有）

| 原语 | 命令 | 什么时候用 |
|---|---|---|
| 看 | `shot --out X` / `shot --crop x,y,w,h` | 每回合开头；复核时 |
| 点 | `tap X Y` | 任何固定按钮（已标定的） |
| 连点 | `tapmany "x,y;x,y"` | 攒费用、快速连点同一处 |
| 滑 | `swipe x1 y1 x2 y2 --ms 400` | **放干员 = 从卡片拖到格子** |
| 返回 | `back` | 退出当前界面（别乱按，可能触发退出确认） |
| 打字 | `type 123456` | 输房间号/搜索词（只支持字母数字和 `_ . -`） |
| 认界面 | `state` | 拿 `assets/templates/` 里的模板判断"现在是哪个界面" |
| 找图 | `match --template assets/templates/x.png` | 判断"现在是不是某个界面" |
| 格子 | `tile 3 2` | 查第 3 列第 2 行的屏幕坐标 |

## 4. 决策清单 schema

`act` 只认这几种 op，**不要自己发明**：

```json
{
  "steps": [
    {"op": "card",   "card": 2},
    {"op": "buy",    "slot": 3},
    {"op": "deploy", "card": 1, "tile": [4, 2], "facing": "right"},
    {"op": "skill",  "tile": [4, 2]},
    {"op": "tap",    "target": "screens.room.准备"},
    {"op": "wait",   "seconds": 1.5},
    {"op": "shot",   "name": "after-buy.png"}
  ]
}
```

- `tile` 是**格子坐标**（列, 行），不是像素。列/行从 0 开始。
- `facing` 只能是 `up / down / left / right`，指干员面朝哪边（一般朝敌人来路）。
- 想先看计划对不对：`act plan.json --dry`，只打印不点。

## 5. 坐标怎么来（calib.json）

所有像素都写在 `core/calib.json`，改它不改代码。字段最少的可战斗集：

- `field.corners`：菱形战场四个顶点（最左 / 最上 / 最右 / 最下格子的中心）
- `field.cols` / `field.rows`：格子数
- `shop.slots`：商店槽位中心，按从左到右、从上到下
- `operator_bar.cards`：底部卡片中心
- `facing.*`：放完干员后四个朝向箭头
- `skill.button`：选中场上干员后出现的技能键
- `screens.room.{准备,加入}` 等：各界面固定按钮

单点写入：

```powershell
python core\cli.py calib --set field.corners.left "412,860"
python core\cli.py calib --set screens.room.准备 "1500,980"
```

标完自测：`python core\cli.py tile 0 0` 应该正好落在战场最左那格的中心；
`tile 7 4` 落在最右那格。偏了就重标角点（偏差 >8px 说明菱形不是等距的，改用两点验证）。

## 6. 策略（改 md 不改代码）

- `skill/strategies/selfish.md`：先保自己半边，攒费打爆发。
- `skill/strategies/support.md`：给队友补位、优先治疗/控制/减速。

换策略 = 换一个文件读。玩家在插件页选的那一项，本质就是告诉模型"读哪份"。

## 7. 干员库与借用（30 个名额）

1. 第一次跑 `python core\cli.py shot --out shots\roster-1.png`，在干员列表页翻两屏截图。
2. 模型读图，把"有的干员 + 精英等级 + 是否满级"写进 `core/calib.json` 的 `roster.operators`
   （格式：`{"name":"玛恩纳","elite":2,"level":90,"class":"近卫"}`）。
3. 借用决策：按当前策略算权重，从 roster 里挑 30 个，输出成 `borrow-plan.md` 给主账号照着摆。

## 8. 出问题怎么办

| 现象 | 判断 | 处理 |
|---|---|---|
| 点了没反应 | 界面还没加载完 / 坐标偏 | 重截屏 → 再点一次 → 两次无效就停，别连点 |
| `act` 报"未标定" | calib 缺字段 | 回第 5 节补字段，别猜坐标 |
| 掉线 / 被踢出房间 | 网络或同号顶号 | 停手，把截图给主人，不自动重连 |
| 卡在加载 | 资源没下完 | `shot` 看百分比，等着 |
| 节奏跟不上 | 操作预算 2–3s/次 | 换成辅助位、少决策、只在关键节点动 |

## 9. 红线

- 不输入、不保存、不转发任何账号密码/验证码；登录只由人工在模拟器里做。
- 不碰支付、不碰商城、不改游戏包（只点屏幕和看屏幕）。
- 不确定的界面不猜：宁可不点，也不要乱点导致给队友添乱。
- 每局开始前先在 `shots/` 留一张开局图，出问题能回看。

## 10. 现状（会随进度更新）

- [x] 手：adb 连通、截屏、点击、滑动、批量点击（实测通过）
- [x] 眼：模板匹配（opencv 已装，numpy 兜底）
- [ ] 标定：等资源下完进游戏后做
- [ ] 进房：识别好友房 → 输入房间号 → 准备
- [ ] 战斗：买 → 放 → 朝向 → 技能 的最小闭环
- [ ] 策略：自私 / 辅助 两套
- [ ] 插件：设置页（账号、昵称、策略下拉、干员预览）
