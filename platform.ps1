# The platform on this computer: .\platform.ps1 check | setup [--demo] | start | autostart | stop | status | watch | logs | token | backup | restore
# See docs/upgrade/DEPLOYMENT_GUIDE.md. Works in Windows PowerShell 5.1 and PowerShell 7.
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Create the Python environment first:"
    Write-Host "  py -3.12 -m venv .venv"
    Write-Host "  .\.venv\Scripts\python -m pip install -r requirements-platform.txt"
    exit 2
}
Push-Location $PSScriptRoot
try { & $python -m tools.platform_ctl @args; $code = $LASTEXITCODE } finally { Pop-Location }
exit $code
