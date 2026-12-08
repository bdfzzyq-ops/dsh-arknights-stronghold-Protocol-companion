# 地图登记表

规则：遇到地图先查本表是否已登记，未登记就按「点角法」登记（用户 m01476 定的流程）。

## 点角法登记流程（现行）
1. `ensure_shop_closed` → 截图当成底图；
2. `python tools/grid_axes.py --src <shot> --out shots/grid10_clean.png --step 10 --mid 50 --major 100` 打 10px 刻度；
3. `python tools/pick4.py --src shots/grid10_clean.png --out docs/maps/<id>/picks.jsonl --layer ground`，用鼠标点每格四个角，编号手填；
4. `python tools/picks_to_cells.py <picks.jsonl> --src shots/grid10_clean.png --out <id>/ground_grid.json`（实测格）；
5. `python tools/final_grid.py --cells <id>/ground_grid.json --kmin .. --kmax .. --jmin .. --jmax .. --out <id>/ground_cells.json`（整层推算，落点用这个）。

## 已登记

### M_sand01（沙原双红门）
一张图两层，各自一套坐标：

**地面层（可部署）** — `docs/maps/M_sand01_dev/`
- 实测格：`ground_grid.json`（19 格，用户手点四角）
- 整层成品：`ground_cells.json` — 范围 **k=3~11、j=3~6**，36 格，全部由实测格拟合单应推算；残差 mean 3.32px
- 已知性质：(3,3) 蓝门、(11,3) 红门、(11,6) 红门、(10,4)(10,5)(10,6) 不可部署
- 出图：`shots/ground_final.png`

**高台层（不部署，只有整备区与障碍）** — `docs/maps/M_sand01_dev/high_cells.json`
- 84 格（k=1~12 × j=1~7），几何来自 `high_j1to7.json`（行报数 + 单应拟合，残差 mean 4.37px）
- 性质（用户 m01592 口述，`tools/high_zones.py` 落实）：
  - 干员整备区 `bench_unit`：(1,1)~(10,1)
  - 装备整备区 `bench_equip`：(5,2)~(9,2)
  - 障碍 `obstacle`：(1,2)~(4,2)、(10,2)、(11,2)、(2,4)~(3,6)、(6,7)、(7,7)、(6,3)~(8,3)、(11,4)、(11,5)
  - 其余 `unknown`
- 出图：`shots/high_zones.png`

**注意**：地面层与高台层的 (k,j) 是两套独立编号，屏幕坐标不同，取落点时必须先说明层。

## 历史记录（作废，勿用）
- `docs/maps/m_desert_01.json` / `m_desert_01.png`：按 2559x1599 用户截图线性缩放得到的 84 格，未在本机 1K 帧上校准。
- `docs/maps/M_sand01_dev/high_j1to7.json`、`anno_nature.json`：行式报数 + 人工判性质，与点角法不一致。

## 分辨率注意
- 用户截图 2559x1599（1.60）与本机帧 1920x1080（1.78）版面不同，网格参数不能直接换算；一切以本机 1K 帧上点出来的为准。
