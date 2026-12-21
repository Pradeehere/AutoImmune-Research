# Verify the published tables against the raw evidence, regenerate derived views, and log hashes.
#
#   powershell -ExecutionPolicy Bypass -File reproduce.ps1               # verify (minutes, no Docker): fails if results/ is stale
#   powershell -ExecutionPolicy Bypass -File reproduce.ps1 -Regenerate   # if stale, regenerate results/ (analyse.py archives the
#                                                                        # previous outputs in results\archive\ first)
#   powershell -ExecutionPolicy Bypass -File reproduce.ps1 -Oracle       # also re-run the offline oracle (Docker, ~30+ min) into
#                                                                        # results\oracle_rerun\ (never over the published report/labels)
#   powershell -ExecutionPolicy Bypass -File reproduce.ps1 -Tests        # also run the full test suite (Docker, ~50 min). It replaces the
#                                                                        # running container autoimmune-app: stop a demo first
#
# Order (P01, TESTS-TOOLING-11): tests; analyse.py --check BEFORE anything is regenerated, so stale or altered tables make
# the script fail instead of being silently replaced; results/ is rewritten only with -Regenerate; then the dashboard and
# the current manifest. Every step's exit code is checked.
# Raw inputs (never rewritten): results/evidence.jsonl, runs/*/, faults/*/, cache/.
# Outputs: results/dashboard.html, docs/audit/current_manifest.json (the frozen S0 baseline_manifest.json is never
#          overwritten), results/*.csv + results/pilot_report.md (only with -Regenerate), results\oracle_rerun\ (with
#          -Oracle), and docs/audit/reproduction_log.txt with SHA-256 of every output.
param([switch]$Oracle, [switch]$Tests, [switch]$Regenerate)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    py -3.12 -m venv .venv
    .\.venv\Scripts\pip install -r requirements-platform.txt   # requirements.lock plus the platform packages the tests import
}
$py = ".\.venv\Scripts\python.exe"

if ($Tests)  { & $py -m pytest -rs;           if ($LASTEXITCODE) { throw "tests failed" } }
else         { & $py -m pytest -q -m "not docker"; if ($LASTEXITCODE) { throw "tests failed" } }
if ($Oracle) {
    # Re-labelling the published labels needs two-person review (P12): the re-run goes to its own directory.
    & $py tools\oracle.py --workers 3 --out results\oracle_rerun\oracle_report.jsonl --labels-out results\oracle_rerun\labels; if ($LASTEXITCODE) { throw "oracle failed or left candidates unknown (see results\oracle_rerun\)" }
}

& $py analyse.py --check; $stale = $LASTEXITCODE
if ($stale) {
    if (-not $Regenerate) { throw "results/ is stale or altered: it is not what the raw evidence produces. Nothing was replaced. Review the difference, then re-run with -Regenerate." }
    Write-Warning "results/ is stale; regenerating because -Regenerate was given (previous outputs are archived in results\archive\)"
    & $py analyse.py --quiet;          if ($LASTEXITCODE) { throw "analyse failed" }
    & $py analyse.py --check;          if ($LASTEXITCODE) { throw "results are still stale after regeneration" }
}
& $py tools\make_dashboard.py | Out-Null;                                     if ($LASTEXITCODE) { throw "make_dashboard failed" }
& $py tools\audit_baseline.py --out docs\audit\current_manifest.json | Out-Null; if ($LASTEXITCODE) { throw "audit_baseline failed" }

$log = "docs\audit\reproduction_log.txt"
"Reproduction run $(Get-Date -Format o) on $env:COMPUTERNAME, code $(git rev-parse --short HEAD)" | Out-File $log -Encoding utf8
Get-ChildItem results -File | Where-Object { $_.Extension -in ".csv", ".md", ".jsonl", ".html" } | Sort-Object Name |
    ForEach-Object { "{0}  {1}" -f (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower(), "results/$($_.Name)" } |
    Out-File $log -Append -Encoding utf8
Write-Host "Done. Hashes in $log"
