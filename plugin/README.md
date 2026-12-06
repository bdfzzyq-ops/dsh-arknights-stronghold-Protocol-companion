# arknights-pilot-dsh

把 `arknights-pilot` 的 Python CLI（`core/cli.py`）包成 DSH 插件：模型拿到 8 个工具直接驱动雷电模拟器，
玩家在「设置 → 插件 → 明日方舟·卫戍协议陪玩」里填四行设置。

外壳只做转发：所有设备操作仍然是 `python core/cli.py <子命令>`，本插件不复制任何坐标表、不碰 `core/*.py`。

## 目录

```
plugin/
  package.json          # bundle 清单（dsh.bundle.patch / dsh.client）
  cordis.patch.yml      # 插入行 id=arknights-pilot, name=arknights-pilot-dsh
  index.js              # Host 半：8 个工具 + 配置读写 + 状态路由
  client.js             # 客户端半：plugins.bundle.config 里的设置页
  locale/{en,zh}.json   # 插件页标题/描述/detail 指针
  docs/DETAIL.md|.zh.md # detail 文档（只允许一行图）
  docs/preview.svg      # 640x300 无文字示意图
  icon.svg
  tools/smoke.mjs       # 无 DSH 也能跑的 CLI 冒烟
  tools/host-check.mjs  # 用真 dsh-tools 校验工具/路由/持久化
```

## 安装

前提：DSH 桌面版（profile `desktop`）、Node ≥ 22.13、本机 python、`D:\leidian\LDPlayer14\adb.exe`。

```powershell
# 方式 A：让 DSH 装（推荐）
plugin_manager action=install_bundle target="D:\Project\arknights-pilot\plugin"

# 方式 B：等价于把本目录作为本地包链进 profile，然后再 install
# 在 profile 目录外执行，不要手写 profile/package.json
```

装完 `plugin_manager action=list_plugins` 里应出现 `arknights-pilot-dsh`，`enabled` 为 true。

## 启用与打开设置页

1. 重启 DSH（或重新加载窗口）。
2. 设置 → 插件 → 找到「明日方舟·卫戍协议陪玩」，页面顶部就是设置表单（`plugins.bundle.config` 槽）。
3. 表单下面是只读的「当前状态」面板：分辨率 / adb / 是否已进游戏 / calib 是否标定完成，来自 `ark_info`。

设置存到 `$DSH_HOME/arknights-pilot.json`（默认 `C:\Users\bdfzz\.dsh\arknights-pilot.json`），
Host 通过 `GET/POST /_dsh/arknights-pilot/config` 读写，状态走 `GET /_dsh/arknights-pilot/status`。
两个路由都只接受回环来源；POST 只写白名单字段。

## 设置项

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `serial` | 文本 | `127.0.0.1:5555` | 注入成 `ARK_SERIAL` |
| `mainPlayerName` | 文本 | 空 | 主账号昵称，纯文本透传，不做任何校验/登录 |
| `strategy` | 单选 | `selfish` | `selfish` 自私 / `support` 辅助；**只存值**，模型据此读 `skill/strategies/<值>.md` |
| `autoJoin` | 布尔 | false | 开房后是否自动加入；只存值，由模型行为体现 |
| `repoRoot` | 文本 | `D:\Project\arknights-pilot` | 插件调用 CLI 的工作目录 |
| `pythonPath` | 文本 | `D:\Program Files\Python\python.exe` | |
| `adbPath` | 文本 | `D:\leidian\LDPlayer14\adb.exe` | 注入成 `ARK_ADB` |

环境变量注入是唯一的连接点：`core/device.py` 本来就先读 `ARK_SERIAL` / `ARK_ADB`，所以不需要改 core。

## 工具

| 工具 | 参数 | 底层 | 返回 |
| --- | --- | --- | --- |
| `ark_info` | — | `info` | `adb, serial, resolution, arknights_installed, foreground, calib_ready, calib_missing` |
| `ark_shot` | `scale?`(默认 0.6) `crop?` | `shot --out shots/plugin-<ts>.png --scale S` | `path, shape, capture_ms` |
| `ark_state` | `threshold?` | `state` | 当前界面判定 |
| `ark_act` | `plan`(必填) `dry?` `stopOnError?` | 先写 `shots/plan-<ts>.json`，再 `act <file> [--dry] [--stop-on-error]` | `steps, count, failed` |
| `ark_tap` | `x, y` | `tap x y` | 少用：坐标必须来自 `core/calib.json` |
| `ark_swipe` | `x1,y1,x2,y2, ms?` | `swipe ...` | 少用：同上 |
| `ark_calib_get` | — | `calib` | `calib, missing` |
| `ark_calib_set` | `path, value` | `calib --set PATH VALUE` | `saved, set, value` |

`ark_act` 的 plan 结构见 `../examples/plan-sample.json`：`{steps:[{op:'tap', target:'menu.start'} | {op:'deploy', card, tile:[c,r], facing, ms} | {op:'wait', seconds} | {op:'shot', name} ...]}`。
每步失败会记进 `steps[i].error` 而不是中断（除非 `stopOnError`）。建议先 `dry:true` 看解析结果。

所有工具 30s 超时；失败时把 stderr 原文放在 `error.stderr` 里回给模型，不做吞错。

## 红线

不存账号密码、不存验证码、不调用任何登录接口；设置页里没有密码框。`mainPlayerName` 只是给模型看的称呼。

## 已知限制

- **calib 未标定**：当前 `core/calib.json` 有 11 个键是 `null`（`field.*`、`field.cols/rows`、`shop.slots`、`operator_bar.cards`、`facing.right`、`screens.room.准备`、`screens.room.加入`）。这些没填之前，`ark_act` 里凡是用 `target` 名字或 tile 的步骤都会失败（会返回 `error`，不会乱点）。
- **资源还在下载时不要点屏**：验证只跑过 `info` / `shot` / `state`，`tap/swipe/act` 没有在实机上验证过。
- **策略只是值**：`strategy` 不改变插件行为，需要模型自己读 `skill/strategies/selfish.md` 或 `support.md`。
- **客户端只做了语法级验证**：本机 ASAR 里没有可解析的 `react`/`react-dom`，设置页的真实渲染要在装好后于 `http://127.0.0.1:<port>` 里人工确认。

## 自检

```powershell
node tools/smoke.mjs                  # 直接跑 CLI：info + calib
node tools/smoke.mjs --shot           # 额外截一张
$env:ELECTRON_RUN_AS_NODE='1'
& $env:DSH_NODE_EXECUTABLE tools/host-check.mjs   # 真 dsh-tools 校验：工具/路由/持久化/403
```

`host-check.mjs` 会临时改配置并自动还原 `strategy`，不会动 `core/`。

## 卸载

`plugin_manager action=remove_bundle target=arknights-pilot-dsh`；配置文件留在 `$DSH_HOME/arknights-pilot.json`，需要就手动删。
