# 模拟器环境（2026-12-06 换机记录）

## 为什么弃用雷电
- LDPlayer14（14.0.39.1，`D:\leidian\LDPlayer14`，`127.0.0.1:5555`）**收不到"按住 + 移动"的手势**：
  `input motionevent DOWN→MOVE→UP` 单批、`input swipe`、`input draganddrop`、原始 `sendevent`、宿主机 `SetCursorPos`+`mouse_event` 全部无效，
  游戏只认"点"不认"拖"；教程期曾成功过，原因未定论。
- 已按用户要求连 vms 一起删：`tools/uninstall_ld.ps1 -PurgeVm`，注册表无残留、`D:\leidian` 已删、D 盘可用 115.6 GB。

## MuMu 12（当前唯一环境）
| 项 | 值 |
|---|---|
| 安装包 | `D:\Project\_installers\MuMu12-nemux-12.1.2.exe`（729.3 MB，52s 下完） |
| 来源 | `https://a11.gdl.netease.com/MuMu-setup-nemux-V12.1.2.4135-0616190017.exe` |
| SHA256 | `FCD6DAC7CB1866D5E90FA44F16BDF071A9F3A6464481AD19E9BC36A05B14980F` |
| 签名 | Valid · `CN="NetEase (Hangzhou) Network Co., Ltd"` · DigiCert G4 Code Signing |
| 安装位置 | `D:\Program Files\Netease\MuMu\`（虚拟化 `C:\Program Files\MuMuNxVbox`） |
| Android | 15.0 · x86_64 · `wm size` = 1080x1920 @280dpi（横屏截图 1920x1080） |
| adb | `D:\Program Files\Netease\MuMu\nx_device\15.0\shell\adb.exe` |
| serial | `127.0.0.1:16384`（`adb connect 127.0.0.1:16384` 后才出现在 devices） |
| 管理 CLI | `D:\Program Files\Netease\MuMu\nx_main\MuMuManager.exe info -v 0` / `adb -v 0` |

## 关键验证：拖拽在 MuMu 上有效
- 用 `Device.drag(1500,420,1230,260,hold_ms=1200,steps=15,step_ms=40)` 拖桌面「游戏中心」图标 → **图标真的换位并触发点击**（棋盘灰度差 181647，雷电从未超过 600）。
- 结论：`core/device.py` 的 `drag()/deploy()/place_unit()` 逻辑本身是对的，之前是被雷电的输入层吃掉。

## 代码改动
- `core/device.py::find_adb()`：MuMu 的 adb 优先（`nx_device/*/shell/adb.exe`、`nx_main/adb.exe`），雷电路径降为兜底。
- `core/device.py::_pick_serial()`：先 `adb connect 127.0.0.1:16384`，再在确认列表里**优先取 127.0.0.1 开头的** serial。
- 自检：`python tools/verify_mumu.py`（含 `--drag` 判据 diff>5000）。

## 踩坑备忘
- 官网 `mumu.163.com/download` 的按钮是 JS，静态页无直链；`adl.netease.com/d/g/a11/c/gw` 返回的是**手机 APK 落地页**。
- 探测安装包必须看 `HEAD` 的 `Content-Length`/重定向目标：`Invoke-WebRequest -Headers @{Range='bytes=0-0'}` 一律返回 206，会骗人。
- GitHub 资产直连仍被墙（`api.github.com` 通、`github.com` 443 超时），代理 `127.0.0.1:10090` 已关。
- MuMu 12 的 `wm size` 报竖屏、`screencap` 出横屏 1920x1080 —— 标定一律以**截图实际尺寸**为准。
