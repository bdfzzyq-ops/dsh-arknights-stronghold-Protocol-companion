$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Invoke-CheckedProcess($exe, [string[]]$paramsList) {
    & $exe @paramsList
    if ($LASTEXITCODE -ne 0) { throw "Failed: $exe $paramsList" }
}
if (!(Test-Path .venv\Scripts\python.exe)) {
    Invoke-CheckedProcess python @('-m','venv','.venv')
}
$py = '.venv\Scripts\python.exe'
Invoke-CheckedProcess $py @('-m','pip','install','-r','requirements-offline.txt')
Invoke-CheckedProcess $py @('prepare.py')
Invoke-CheckedProcess node @('policy.mjs','--smoke')
Invoke-CheckedProcess $py @('-m','unittest','-v')
Invoke-CheckedProcess $py @('offline.py')
