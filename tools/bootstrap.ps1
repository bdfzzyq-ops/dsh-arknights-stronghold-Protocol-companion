# 环境自举：检查雷电模拟器 / adb / python / 明日方舟，缺什么说什么
# 用法：powershell -ExecutionPolicy Bypass -File .\tools\bootstrap.ps1

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Say($msg) { Write-Host "[ark] $msg" }
function Warn($msg) { Write-Host "[ark] $msg" -ForegroundColor Yellow }
function Bad($msg)  { Write-Host "[ark] $msg" -ForegroundColor Red }

Say "仓库: $root"

# ---------- 1. python ----------
$py = "D:\Program Files\Python\python.exe"
if (-not (Test-Path $py)) { $py = (Get-Command python -ErrorAction SilentlyContinue).Source }
if (-not $py) { Bad "找不到 python，先装 Python 3.10+ 并勾选 Add to PATH"; exit 1 }
Say "python: $py ($(& $py -V 2>&1))"

# ---------- 2. adb ----------
$cands = @("D:\leidian\LDPlayer14\adb.exe", "D:\leidian\LDPlayer9\adb.exe")
$adb = $cands | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $adb) { $adb = (Get-Command adb -ErrorAction SilentlyContinue).Source }
if (-not $adb) { Bad "找不到 adb。装雷电模拟器（自带 adb）或 winget install Google.PlatformTools"; exit 1 }
Say "adb: $adb"

# ---------- 3. 模拟器进程 ----------
$proc = Get-Process dnplayer, LdVBoxHeadless -ErrorAction SilentlyContinue
if (-not $proc) {
    Warn "模拟器没在跑，尝试启动 D:\leidian\LDPlayer14\dnplayer.exe"
    $exe = "D:\leidian\LDPlayer14\dnplayer.exe"
    if (Test-Path $exe) { Start-Process $exe; Start-Sleep -Seconds 25 } else { Bad "找不到 dnplayer.exe，请手动打开雷电模拟器"; exit 1 }
}

# ---------- 4. 连接设备 ----------
& $adb connect 127.0.0.1:5555 | Out-Null
$devices = & $adb devices | Select-String "device$"
if (-not $devices) { Bad "adb 没连上设备，检查模拟器是否启动、是否开了 ADB 调试"; exit 1 }
Say ("设备: " + (($devices | ForEach-Object { $_.ToString().Split("`t")[0] }) -join ", "))

# ---------- 5. 游戏在不在 ----------
$pkgs = & $adb shell pm list packages 2>$null
if ($pkgs -match "com.hypergryph.arknights") { Say "明日方舟: 已安装" } else { Bad "没装明日方舟，先在模拟器里装好并登录一次" }

# ---------- 6. 依赖 ----------
& $py -c "import numpy, cv2" 2>$null
if ($LASTEXITCODE -ne 0) {
    Say "装依赖: numpy opencv-python-headless pillow"
    & $py -m pip install -q -r requirements.txt
}

# ---------- 7. 自检 ----------
Say "自检："
& $py core\cli.py info
Say "完成。下一步：python core\cli.py shot --out shots\check.png"
