# arknights-pilot · 让 DSH 陪你在明日方舟里打「卫戍协议」

**通过 MuMu 模拟器 + ADB，把「卫戍协议」的每一回合交给脚本执行，AI 只负责看图出参数。**

一句话原则：**点哪个像素是死的，点什么由 AI 决定。**
AI 只说「买第 3 张卡」「把霍尔海雅放到 (8,5) 朝左」，坐标全部由脚本查表算出来，手指不会落到隔壁格。

---

## 三步装起来（clone 即用）

```bash
git clone https://github.com/bdfzzyq-ops/dsh-arknights-stronghold-Protocol-companion.git
cd dsh-arknights-stronghold-Protocol-companion
```

**① 装环境**（Windows 用 `install.ps1`，Linux/macOS 用 `install.sh`）

```powershell
# Windows
powershell -ExecutionPolicy Bypass -File .\install.ps1
# Linux / macOS
bash install.sh
```

脚本做三件事：把仓库内的 `skills\arknights-ws-*`（44 个技能）复制到 `~/.dsh/skills/`、按 `requirements.txt` 装依赖（numpy / opencv-python-headless / pillow）、尽量装上 rapidocr（可选，只为卡面识别提速）。

**② 连模拟器**：MuMu 开 1920x1080，`adb connect 127.0.0.1:16384`。

**③ 冒烟（只读，不动屏幕）**

```bash
python core/cli.py --serial 127.0.0.1:16384 info
python -m core.flows plan
```

能打印出 `state` / `acts` / `summary` 就说明链路通了；然后再 `run --dry` 演练、`run` 真跑一轮、`auto --rounds 15` 整局挂机。

> 需要 DSH（DeepSeek Harness）才能用那 44 个技能：技能装在 `~/.dsh/skills/` 下，DSH 启动时会自动发现。纯脚本跑（`core/cli.py`、`core/flows.py`）不需要 DSH。

---

## 工程区（2026-12-08 搬迁）

| 项 | 值 |
|---|---|
| 工程根 | `D:\卫戍协议伴侣`（代码 / 文档 / 素材 / 截图 / 插件全在这里） |
| 旧位置 | `D:\Project\arknights-pilot` 仅作备份保留，不再写入 |
| 模拟器 | MuMu 12 仍在 `D:\Program Files\Netease\MuMu\nx_device\15.0`（未随工程搬迁，配置里按绝对路径引用） |
| adb | `D:\Program Files\Netease\MuMu\nx_device\15.0\shell\adb.exe` |
| Python | `D:\Program Files\Python\python.exe`，依赖 numpy / opencv-python-headless / pillow（已装） |
| 插件 | `arknights-pilot-dsh` 以 junction 指向 `D:\卫戍协议伴侣\plugin`，配置存 `~/.dsh/arknights-pilot.json` |
| 生效条件 | 插件模块路径换了目标，**重启 DSH** 后 ark_* 工具才从新工程区加载代码 |

## 当前状态（2026-12-08）

| 项 | 状态 |
|---|---|
| 设备 | MuMu，serial `127.0.0.1:16384`，帧 1920×1080 |
| 入口 | `python core/cli.py --serial 127.0.0.1:16384 <cmd>` |
| 地图标定 | `M_sand01` 地面 36 格（k3~11 × j3~6），拟合 mean **3.32 px**；高台 84 格 mean 4.37 px |
| 已跑通 | 买卡（双击）、卖人、三合一三选一、战术决策、休整期/作战期切换、断线重连、`scan()` 全场台账 |
| 实机实战 | 卫戍协议「规程等级 1」打到 **第 11 回合**，生命 26/29，精准盟约阶段 II 生效 |
| 未完成 | 放置/装备/替换/售卖各 5 次成功率验收 |

---

## 三层结构

| 层 | 职责 | 文件 |
|---|---|---|
| **手** | ADB 截屏、点击、拖拽 | `core/device.py`（`tap / swipe / drag_dd / capture_png`） |
| **眼** | 格网换算、模板匹配、面板识别 | `core/battle.py`（`cell_pt / cell_center`）、`core/vision.py`、`core/grid.py`、`tools/sync_board.py` |
| **脑** | 策略文档、盟约/干员资料、本局台账 | `docs/`、`docs/board_state.json`、`~/.dsh/skills/arknights-ws-*` |

`core/battle.py` 是**唯一动作出口**：`place / equip / sell / replace` 四个动作都从这里出，禁止在脚本里写裸 `dev.tap` 操作棋盘（`tools/audit_cell_rule.py` 会做 AST 检查）。

---

## 常用命令

```powershell
cd D:\卫戍协议伴侣

# 看设备与前台界面
python core/cli.py --serial 127.0.0.1:16384 info

# 截图
python core/cli.py --serial 127.0.0.1:16384 shot --out shots/now.png

# 全场面板扫描（点格心 → 判面板 → 读名字/朝向/装备）
python -c "import sys;sys.path[:0]=[r'D:\卫戍协议伴侣',r'D:\卫戍协议伴侣\tools'];import sync_board as s;print(s.scan())"

# 台账
python tools/board.py show
python tools/board.py set 8,5 霍尔海雅
python tools/board.py money 8

# 放置 + 面板级验证
python tools/place_verify.py <slot>
```

---

## 关键坐标与交互规律

| 交互 | 做法 |
|---|---|
| 买卡 | 双击卡牌下半截（`y≈850~900`），两击间隔 ~0.42s；卡牌 x 每轮按当帧量 |
| 展开/收起商店 | `(1740,790)`；商店收起时整备区拖不动 |
| 准备就绪 | 右上 `(1738,170)`，多数情况还要点一次确认 |
| 刷新 / 冻结 | `(1800,683)` / `(1558,683)` |
| 干员面板「出售」 | 面板中部橙框 `(958,483)` |
| 扫描点格子 | **点格心**（不是格心上方），箱子不会挡 |
| 朝向 | 看脚下橙色箭头；被遮挡/找不到箭头记 `up` |
| 装备 | 看面板左下那个框：白框 = 普通装备，金框 = 精锐装备 |
| 打断/关弹窗 | 按返回键可能弹「确认要暂时离开模拟吗」，要选**取消** |

---

## 已知坑（踩过的）

- `cell_pt` 只加 `dx/dy` 不乘 `scale`，相机缩放时落点会偏；
- `settle()` 的蓝门质心会被「选中干员的蓝色攻击范围框」污染，`scale/dx/dy` 未必可信；
- `sell(pos=(x,y))` 用的是像素坐标，整备区每轮都在漂，位置一错就卖错人（踩过两次）；
- 整备区满 10/10 时游戏提示「干员已满，无法继续调度干员」，此时 `place()` 的替换也会失败；
- `scan()` 的 `has_panel` 不能只看亮度（亮色立绘会打穿），要比较点击前后左半屏差分；
- 头顶「装备胶囊」在沙地上的金色掩膜会误检一片，装备只能从面板左下读。

---

## 目录

```
core/                 主体：device / battle / screens / vision / grid / touch / ik / actions / loop / cli
tools/                辅助脚本
  sync_board.py         scan()/sync()：全场盘点（名字 / 朝向 / 装备 / 精英）
  board.py              台账 CLI
  shop.py               buy_at / buy_slot / card_centers
  place_verify.py       place 之后的面板级验证
  audit_cell_rule.py    AST 检查：动作函数里不许出现裸 tap
  _patch_* / _probe_*   一次性补丁与探针（可清理）
docs/
  board_state.json      本局台账（回合 / 资金 / 场上 / 整备区 / 盟约 / field_scan）
  maps/M_sand01_dev/    ground_cells.json / high_cells.json
  格网核对.md / place失效排查.md / 精准盟约.md / 卫戍协议-资料.md / 函数清单.md / 规矩.md
shots/                截图（sync/ deploy/ sell/）
skill/                旧版 DSH skill（现行 skill 在 ~/.dsh/skills/arknights-ws-*）
assets/ examples/ logs/ plugin/ vendor/
```

---

## 边界

只点屏幕、只看屏幕。不改游戏包、不做任何注入，异常时留一张 `shots/` 截图回看。

MIT License
