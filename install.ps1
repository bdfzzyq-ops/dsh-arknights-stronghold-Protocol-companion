$ErrorActionPreference = 'Stop'
$python = (Get-Command python.exe -ErrorAction Stop).Source
& $python -c "import tkinter,sys; assert sys.version_info >= (3,10)"
if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.10+ with Tk first.' }
$target = Join-Path $env:LOCALAPPDATA 'StrongholdCapture'
New-Item -Path $target -ItemType Directory -Force | Out-Null
Copy-Item (Join-Path $PSScriptRoot 'companion.pyw') $target -Force
$desktop = [Environment]::GetFolderPath('Desktop')
$link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $desktop 'Stronghold Capture.lnk'))
$link.TargetPath = Join-Path (Split-Path $python) 'pythonw.exe'
if (!(Test-Path $link.TargetPath)) { $link.TargetPath = $python }
$link.Arguments = '"' + (Join-Path $target 'companion.pyw') + '"'
$link.WorkingDirectory = $target
$link.Save()
