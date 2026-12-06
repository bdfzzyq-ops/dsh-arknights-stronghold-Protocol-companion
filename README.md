# arknights-pilot · 让 DSH 陪你在明日方舟里打「卫戍协议」

**通过雷电模拟器，让 DSH 陪你玩卫戍协议！**（ADB-driven co-op companion for Arknights: Stronghold Protocol）

给 AI 一双手（ADB 控模拟器）和一个脑子（策略文档），让它用第二个账号进你的房间，跟你一起打双人联机关卡。

> 现状：**手和眼已跑通**（截屏 0.6s、点击 0.14s、模板匹配），游戏本体资源还在下载（2.8.01，12%）。
> 下一步是进游戏后标定坐标，把「进房 → 买人 → 放人 → 朝向 → 开技能」跑成闭环。

## 这个模式，先把期待摆正

「卫戍协议：盟约」不是普通塔防，是**季节性自走棋 + 塔防，1–4 人合作**：

- **战斗自动打**，玩家只在每回合商店阶段决策：买牌、升本、凑盟约、摆位、卖牌。
  → 对 AI 是好事：商店阶段 20–30 秒，一次决策 2–3 秒，节奏完全够；不需要手速。
- **共享牌池**、等级越高池子越小 → 抢牌/滤牌是真机制，队友之间会互相卡牌。
- **盟约 = 羁绊**，输出主要靠 buff 叠层。
- **局外借用位上限 30 个**，联机有 **ban**，借的可能被禁掉一部分。
- 有单人模式，练手不用拉人。

所以这个项目的重点不是"手速"，是**经济纪律 + 阵容判断**；手和眼只要能可靠地
"看清商店 → 点买 → 拖到格子 → 确认"就够了。

## 它到底是什么

三层，缺一不可：

| 层 | 是什么 | 在哪 |
|---|---|---|
| **手** | ADB 驱动雷电模拟器：截屏、点击、滑动 | `core/device.py` |
| **眼** | 模板匹配 + AI 直接读截图；坐标由 `core/calib.json` 固定 | `core/vision.py`、`core/grid.py` |
| **脑** | 策略文档（自私 / 辅助）、攻略摘录、干员库 | `skill/` |

关键设计：**点哪个像素是死的，点什么由 AI 决定**。
"买商店第 3 格"、"把第 2 张卡放到 (4,2) 朝右"——AI 只说这句话，坐标由脚本查表算出来。
所以同一局无论跑多少次，手指都不会落到隔壁格子上。

## 快速开始

```powershell
cd D:\Project\arknights-pilot
powershell -ExecutionPolicy Bypass -File .\tools\bootstrap.ps1   # 检查模拟器/adb/python
pip install -r requirements.txt
python core\cli.py info        # 应看到 1920x1080 与 com.hypergryph.arknights
python core\cli.py shot --out shots\now.png
```

坐标没标之前，`calib_ready` 是 false——这是正常的，见 `docs/CALIBRATION.md`。

## 给 DSH 的一句话

```
读 https://github.com/<你>/arknights-pilot 的 skill/SKILL.md，然后按里面的自举步骤接管模拟器。
```

skill 里写清了：自举命令、每回合循环、决策清单格式、坐标来源、异常处理、红线。

## 主账号这边要做什么

1. 模拟器里登录自己的号，进「卫戍协议」→ 创建房间（双人）。
2. 把**房间号**和**你的游戏昵称**给 DSH。
3. DSH 那边用第二个账号搜房间加入，双方点准备。
4. 打的过程中 DSH 每次决策 2–3 秒——跟不上就选辅助位，或者降低难度先练。

## 为什么不做"填账号密码自动登录"

明日方舟官服（鹰角账号）的登录是**手机号 + 短信验证码**，没有可长期复用的密码登录；第三方登录（微信/B站）在模拟器里更难自动。
所以方案定为：**人工在模拟器里登录一次，之后保持这个实例不关**，DSH 只操作已登录的界面。
这样也顺带避开了"账号密码存在哪"这种本来就不该由脚本管的事。

## 目录

```
core/            手和眼（Python，无第三方游戏SDK）
  device.py      ADB 设备封装
  vision.py      模板匹配 / 截图读写 / 标注
  grid.py        菱形战场坐标换算
  calib.json     所有像素坐标都在这（标定即可，别改代码）
  cli.py         唯一入口：info / shot / tap / swipe / match / tile / act
skill/           DSH skill：自举 + 战术 + 决策格式
  SKILL.md
  strategies/    自私.md / 辅助.md（换策略=换文档）
tools/           环境自举（bootstrap.ps1）、坐标拾取器（pick.html）
docs/            标定手册、路线图
examples/        决策清单样例
```

## 路线图

- [x] adb 连通、截屏（raw 解析）、点击、滑动、批量点击
- [x] 模板匹配（opencv，装不上时 numpy 兜底）
- [x] 菱形格子 ↔ 像素换算
- [x] 决策清单执行器（`act`，带 `--dry` 预演）
- [ ] 进游戏标定 calib.json
- [ ] 进房（好友房 / 房间号）→ 准备
- [ ] 战斗最小闭环：买 → 放 → 朝向 → 技能
- [ ] 干员库录入 + 30 人借用方案
- [ ] DSH 插件：设置页（账号、昵称、策略下拉、干员预览）
- [ ] 攻略学习：森空岛文本 / B站视频字幕 → 策略文档

## 边界

只点屏幕、只看屏幕。不改游戏包、不碰支付、不代输账号密码和验证码。
每局开局留一张 `shots/` 截图，任何异常都能回看。

## 参考

- 玩法讨论（共享牌池、抢牌/滤牌）：[NGA · 卫戍协议跟队友抢角色机制](https://ngabbs.com/read.php?tid=47890889)、[NGA · 卫戍协议怎么玩](https://ngabbs.com/read.php?tid=47665183)
- 借用位与自选：[NGA · 6 选 2 自选干员 / 借 30 个](https://ngabbs.com/read.php?tid=47864652)、[NGA · ban 与 30 借位](https://ngabbs.com/read.php?tid=47878950)
- 保姆级玩法图解：[小红书 · 卫戍协议保姆级玩法攻略](https://www.xiaohongshu.com/discovery/item/69bb6136000000001f00124d)
- **同人复刻（可离线调试决策循环，不碰真号）**：[Paper-Yuan/Stronghold-Protocol](https://github.com/Paper-Yuan/Stronghold-Protocol)、[sganggs/Stronghold-Protocol](https://github.com/sganggs/Stronghold-Protocol)

MIT License
