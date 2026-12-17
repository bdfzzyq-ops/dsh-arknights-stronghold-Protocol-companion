# 桌面端接手指南

在新目录克隆 companion-v2，使用 Windows Python 3.12（含 Tk）和 Node 22+。请 DSH 或桌面端 Codex 运行下列命令。无需启动 MuMu、登录游戏、提供密钥或开启桥接。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\offline.ps1
```

脚本创建 .venv，安装 OCR，校验固定版本的上游资源，跑模型和测试，再打开离线回放。二次启动用 `.venv\Scripts\python.exe offline.py`。选择原始 16:9 截图，青圈表示推算的卡位。所有图片只在本机处理。窗口未做 Windows 实测。旧版 install.ps1 只安装截图工具。

## 目前的两个独立模块

- replay.py 使用 [MAA 任务配置](https://github.com/MaaAssistantArknights/MaaAssistantArknights/blob/6d2cdf46ec28e371bcb6d00ffe50110cbaf7c19e/resource/tasks/StrongholdProtocol/StrongholdProtocol.json) 的区域及纵坐标，结合历史截图的费用徽章模板和 RapidOCR。仅识别固定四卡满商店，空位、其他主题或不同布局应视为未知。OCR 分数不能证明干员身份。未加载 MaaCore。s26.png 同时用于模板和回归测试，独立样本为原 main 的 shots/_stock_test.png。
- policy.mjs 调用 [AlphaArk](https://github.com/Archettto/alpha-ark) 的 JS forward 和经济模型 v0.3.0。--smoke 使用全零合成输入，只验证推理可运行。常规模式从 stdin 读取上游 tokenizer 的 ti、tf、ptr 和候选 cands，typed array 须转普通数组。输出 act、logits 和 value。未实现将 OCR 结果转为完整对局状态。仅供个人非商业使用，遵守上游许可证和 NOTICE。

`python replay.py image.png --decision decision.json` 可将同一画面的模型购买动作标黄并保存 .runtime/preview.png。idx 从 0 起算。不会校验截图与决策是否来自同一帧，仅限回放，严禁将预览坐标直接用于点击。

## 后续开发顺序

1. 保存不同回合的盟约原图到本地，逐项核对费用、卡名、空位、资金和备战席。补足实际布局及道具字典，未知结果暂停。
2. 对照 training/econ/full/cands.mjs 和 attn/attn.mjs 建立干员 ID 映射、合法动作、经济和站位输入，以同一个上游对局逐步比对。不得用缺失字段填零产生实战决定。
3. 适配 MaaCore 的 StrongholdProtocolTaskPlugin，验证操作前后状态。先在只读模式验证邀请人，再由用户在桌面端实测单次操作。保留暂停、超时和失焦保护。不要将 MAA 刷分任务用于联机。
4. 未实现的部分还有组队、连续对局、站位模型、联防和最终控制面板。桥接仍只接受 check_mumu，不自动拉取代码。
