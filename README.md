# 卫戍协议 · 盟约陪玩助手

[离线商店回放和 AlphaArk 推理测试](OFFLINE.md) 已加入。请优先按此指南运行 offline.ps1。

下文介绍 Windows 只读采集版。仅连接本机 ADB、检查官服前台窗口、截图和导出。无点击、上传、对局决策或 API 调用。

## DSH 安装指令

请将 companion-v2 分支克隆到新目录。确认 Windows 上有 Python 3.10+ 和 tkinter，缺少时用 winget 安装官方 Python 3.12 并刷新 PATH。执行 `powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1`，打开桌面 Stronghold Capture 快捷方式。不要执行 main 分支的旧安装脚本。

## 采集第一次邀请

1. 打开 MuMu 的本地 ADB 调试，确认实例端口。小号登录官服，进入盟约活动主页。使用默认主题和横屏 1920×1080。
2. 核对工具中的 adb.exe 和端口。未找到时选择 MuMu 自带的 adb.exe。选择「活动主页」，点「连接并截图」。
3. 预选「好友邀请」，主号发邀请，弹窗出现时截图。手动接受，选择「房间待准备」再截图。
4. 导出 ZIP。关闭窗口会丢弃内存中的截图。原图可能包含昵称、UID 和好友信息，分享前请遮挡敏感信息，保留邀请人名字区域的布局。无需提供密钥或密码。

## 验收路线

- 先回放邀请截图，验证仅接受指定好友，重名、遮挡、识别不确定均暂停。再在实机验证准备和状态变化。
- 记录商店、整备区、部署前后画面，逐步验证购买、拖动和朝向。操作后状态不符时停止，避免重复消费。
- 将可见状态映射到 [AlphaArk](https://github.com/Archettto/alpha-ark) 经济和站位模型，先离线回放和计时，再验证联机合法动作。优先通关，默认关闭 DeepSeek。
- 验证自动进入、整局、结算、再邀请、断线恢复、暂停停止和诊断。首版只控一个小号，主号可用手机或 PC。多实例和协作权重另行验证。

[MAA 集成文档](https://github.com/MaaAssistantArknights/MaaAssistantArknights/blob/bf524a20b2c1028940f9fa00aeb46e11de65bde9/docs/zh-cn/protocol/integration.md) 中 Alliance 尚未开放。禁止用刷分任务代替联机流程。

测试命令为 `python -m unittest -v`。模拟 ADB 测试不覆盖 Windows 安装和实机兼容性。
