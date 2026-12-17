# DSH 本机诊断

仅在 Windows 上启动一个实例。使用新目录克隆 companion-v2。检查 Python 3.10+ 含 tkinter 和 GitHub CLI，缺少时用 winget 安装 Python.Python.3.12、GitHub.cli 并刷新 PATH。运行 gh auth status，若需登录请让用户在本机浏览器授权，勿输出令牌。需要目标仓库 Contents 读写权限。

找到 MuMu 安装目录下的 adb.exe，核实已开启本地调试的目标实例端口，多个实例时让用户选择。小号官服游戏置于模拟器前台。先运行 python -m unittest -v。将以下变量替换为真实路径和端口，在独立可见的 PowerShell 窗口中运行，保留窗口。

```powershell
python bridge_client.py --adb "$adbPath" --port $port --watch
```

立即检查一次，以后每 120 秒读取 companion-v2 的 bridge/exchange.json。Ctrl+C 退出。无开机启动、远程脚本执行或自动更新。仅上传任务编号、类型、状态和成功时的宽高，仓库可见者均可查看，包括历史记录。截图仅存内存。请勿上传日志、密钥或截图。

submitted 表示回写成功。idle 表示没有新任务。若状态为 check_foreground，检查游戏是否在前台。adb_error 或 check_device 时检查调试授权、路径与端口。修复后可用 gh api 按最新文件 SHA 更新同一文件为仅包含 id 和 task 的新任务，递增 id，task 固定为 check_mumu。每条任务含失败结果也只回复一次。写入冲突会在下一轮重新读取。请勿同时运行多个客户端。
