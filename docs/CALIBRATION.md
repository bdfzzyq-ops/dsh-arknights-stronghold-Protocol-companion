# 标定手册（calib.json 怎么填）

标定 = 告诉脚本"这些按钮在屏幕上的哪个像素"。填一次，之后所有对局都用它。

模拟器分辨率固定 **1920x1080**（已确认），所以填好的坐标在一段时间内不会漂。
如果改了模拟器分辨率或换了机型，全部重标。

## 工具

用 `tools/pick.html`（浏览器打开，拖进一张截图，鼠标点哪就显示哪个坐标）：
坐标是**原图坐标系**（1920x1080），不是窗口缩放后的，直接抄。

```powershell
start tools\pick.html
```

## 顺序：先静态界面，再战斗界面

### A. 静态界面（进游戏前就能标）

| 字段 | 指什么 | 怎么找 |
|---|---|---|
| `screens.room.准备` | 联机房间里的「准备」按钮中心 | 进房间截一张，点按钮中心 |
| `screens.room.加入` | 加入房间入口 | 卫戍协议入口界面 |
| `screens.room.房间号` | 输入房间号的输入框 | 同上 |

```powershell
python core\cli.py calib --set screens.room.准备 "1500,980"
```

### B. 战斗界面（进一局练手才能标）

按这个顺序，**每标一组就验证一次**，别一次填完再测。

**1. 战场四角（最重要）**

`field.corners` 要的是**四个最外格子的中心**，不是地图边框：
- `left` = 最左那格 = 第 0 列第 0 行
- `top` = 最上那格 = 最后一列第 0 行
- `right` = 最右那格 = 最后一列最后一行
- `bottom` = 最下那格 = 第 0 列最后一行

（即 (0,0)=left、(cols-1,0)=top、(cols-1,rows-1)=right、(0,rows-1)=bottom，中间格按菱形双线性插值。）

```powershell
python core\cli.py calib --set field.corners.left   "412,640"
python core\cli.py calib --set field.corners.top    "960,410"
python core\cli.py calib --set field.corners.right  "1508,640"
python core\cli.py calib --set field.corners.bottom "960,868"
python core\cli.py calib --set field.cols 8
python core\cli.py calib --set field.rows 5
```

验证（必须做）：

```powershell
python core\cli.py tile 0 0    # 应落在最左格中心附近
python core\cli.py tile 7 4    # 应落在最右格中心附近
```

偏差 >10px 说明四角标歪了或菱形不等距，重标。

**2. 商店槽位** `shop.slots`：从左到右、从上到下，每个商品卡片的中心。

**3. 干员卡** `operator_bar.cards`：底部卡片条，从左到右。

**4. 朝向箭头** `facing.{up,down,left,right}`：先把任一干员拖到场上，别松手直接松，会弹出四个方向箭头，趁弹窗还在截一张图，量四个箭头中心。

**5. 技能键** `skill.button`：选中场上干员后出现的技能按钮中心。

**6. 加速/暂停**（可选）：`screens.battle.加速`，赶时间时有用。

## 快速自检

```powershell
python core\cli.py calib        # 看还剩哪些字段是 null
python core\cli.py act examples\plan-sample.json --dry   # 预演一份清单，不点屏幕
```

## 常见问题

- **点了没反应**：界面还没加载完（等 1 秒再点）或坐标偏了（重截屏量一次）。
- **点到了隔壁格子**：`field.cols/rows` 填错，或四角不是格子中心而是边框。
- **换了皮肤/活动改版**：静态界面按钮会挪，重跑 A 部分即可，战场四角一般不变。
