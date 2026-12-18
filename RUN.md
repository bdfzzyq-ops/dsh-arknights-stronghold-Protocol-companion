# 规程 13 个人模拟实测

本次运行使用 StrongholdAI V8.1 便携版、MuMu 官服和 Bloodwolf 无复奏多策略模型。工作台经通用 ADB 连接 127.0.0.1:16384。准备环境见 [V3.md](V3.md)。运行日志仅保留在本机 `.runtime/upstream/solo2.log`。

## 复现条件

确认游戏前台为个人独立模拟、已选难度，且没有其他控制程序正在操作。以下命令会实际操作游戏，仅在需要开始或接管单局时使用。结算后停止，按 Ctrl+C 可中断。

```powershell
Set-Location .runtime/upstream/pkg0/StrongholdAI-Solo-AlphaArk-Portable
runtime/python/python.exe -u -X utf8 -s -E stronghold_maa/run_live.py --mode auto --device adb-generic --adb-address 127.0.0.1:16384 --no-hotkeys --brain onnx --model alphaark_bloodwolf --no-auto-next
```

本次在活动主页启动时，单局模式误判为局内接管，一直等休整期。实际操作中先进入独立模拟难度页，停止原进程，确认画面后仅对本次重启将 run_live._at_opening_screen 的返回值设为 True，启用开局节点。节点仍各自识别界面后才执行。此临时调整没有写入上游包，普通命令不包含它。尚未验证从主页无人干预启动。

## 已验证

- 自动点击开始模拟、确认本局信息、扫描 15 个策略并选择众志合一（band_amiya）、进入编队确认和第一回合。
- 首回合购买陨星与霜叶。第二回合处理延迟扣款及装备核对。换位失败时自动核对场上干员。
- 第 3 至 6 回合出现刷新、升级、免费领取、出售、冻结、替换和摆位决策，已进入第 6 回合站位阶段。
- 以上是单局观察，尚未确认结算或通关。没有验证多人模式。速度优化暂停，实验性 OCR 缓存未加载到实机进程。

## 恢复注意事项

先核对当前画面、运行进程和日志时间。对局未结束时不要再次启动第二个控制程序。模型、原图、运行时和对局记忆均未上传。仅凭 Git 提交不能恢复模拟器中的实时对局。
