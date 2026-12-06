# 卸载雷电模拟器（等 MuMu12 验证通过后再执行）
#
# 用法：
#   pwsh -File tools\uninstall_ld.ps1 -ListOnly      # 只看装了哪些雷电组件
#   pwsh -File tools\uninstall_ld.ps1                # 静默卸载全部雷电组件
#   pwsh -File tools\uninstall_ld.ps1 -KeepVm        # 保留 vms 虚拟机数据（默认也保留）
#
# 注意：
#   1. 先跑 MuMu 自检：python tools\verify_mumu.py --drag
#   2. 雷电的 vms 目录（D:\leidian\LDPlayer14\vms）默认**不删**，里面是小号账号数据；
#      要彻底清掉再加 -PurgeVm。
#   3. 卸载用官方 Uninstall.exe /S 静默；找不到时退回 msiexec。

param(
    [switch]$ListOnly,
    [switch]$PurgeVm,
    [string]$LdRoot = "D:\leidian"
)

$ErrorActionPreference = 'Stop'

function Find-LdUninstallers {
    $roots = @(
        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*",
        "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*",
        "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*"
    )
    $found = @()
    foreach ($r in $roots) {
        Get-ItemProperty $r -ErrorAction SilentlyContinue |
            Where-Object { $_.DisplayName -match '雷电|LDPlayer' } |
            ForEach-Object {
                $found += [pscustomobject]@{
                    Name          = $_.DisplayName
                    Version       = $_.DisplayVersion
                    Uninstall     = $_.UninstallString
                    QuietUninstall = $_.QuietUninstallString
                }
            }
    }
    $found
}

$items = Find-LdUninstallers
if (-not $items) {
    Write-Host "注册表里没找到雷电组件。可能已经卸过，或装在别的账户下。" -ForegroundColor Yellow
} else {
    $items | Format-Table -AutoSize
}

if ($ListOnly) { return }

# 先停掉雷电相关进程，否则卸载器会卡在"文件占用"
Get-Process -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match 'dnplayer|LdVBoxSVC|Ld9BoxHeadless|LDPlayer|ldconsole|adb' -and $_.Path -like "*leidian*" } |
    ForEach-Object {
        Write-Host "停止进程 $($_.Name) (pid $($_.Id))"
        Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue
    }

foreach ($it in $items) {
    $cmd = $it.QuietUninstall
    if (-not $cmd) { $cmd = $it.Uninstall }
    if (-not $cmd) { continue }
    Write-Host "`n>>> 卸载：$($it.Name)" -ForegroundColor Cyan
    if ($cmd -match 'msiexec') {
        $argsLine = ($cmd -replace '^.*?msiexec(\.exe)?\s*', '') + " /qn /norestart"
        Start-Process -FilePath "msiexec.exe" -ArgumentList $argsLine -Wait
    } else {
        # "C:\path\Uninstall.exe" /S 这种形式，拆出 exe 与参数
        if ($cmd -match '^\s*"([^"]+)"\s*(.*)$') {
            $exe, $rest = $Matches[1], $Matches[2]
        } elseif ($cmd -match '^\s*(\S+\.exe)\s*(.*)$') {
            $exe, $rest = $Matches[1], $Matches[2]
        } else {
            $exe, $rest = $cmd, ""
        }
        if ($rest -notmatch '/S|/silent|/quiet') { $rest = ($rest + " /S").Trim() }
        try { Start-Process -FilePath $exe -ArgumentList $rest -Wait -ErrorAction Stop }
        catch { Write-Host "   静默卸载失败：$($_.Exception.Message)" -ForegroundColor Red }
    }
}

Start-Sleep -Seconds 3
$left = Find-LdUninstallers
if ($left) {
    Write-Host "`n仍残留：" -ForegroundColor Yellow
    $left | Format-Table -AutoSize
} else {
    Write-Host "`n✓ 注册表里已无雷电组件" -ForegroundColor Green
}

if ($PurgeVm) {
    if (Test-Path $LdRoot) {
        Write-Host "删除 $LdRoot ..." -ForegroundColor Yellow
        Remove-Item $LdRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
} else {
    Write-Host "`n保留 $LdRoot（含 vms 小号数据）。要清掉加 -PurgeVm。"
}
