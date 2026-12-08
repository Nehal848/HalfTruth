$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    if ($env:HALFTRUTH_RUNNER -eq "local" -and (Test-Path ".venv/Scripts/python.exe")) {
        $failed = @()
        & .venv/Scripts/python.exe -m ruff check .; if ($LASTEXITCODE -ne 0) { $failed += "ruff" }
        & .venv/Scripts/python.exe -m black --check .; if ($LASTEXITCODE -ne 0) { $failed += "black" }
        & .venv/Scripts/python.exe -m mypy apps config; if ($LASTEXITCODE -ne 0) { $failed += "mypy" }
        & .venv/Scripts/python.exe -m bandit -r apps config -c .bandit -q; if ($LASTEXITCODE -ne 0) { $failed += "bandit" }
        & .venv/Scripts/python.exe -m pip_audit -r requirements.lock --progress-spinner off; if ($LASTEXITCODE -ne 0) { $failed += "pip-audit" }
        $sw.Stop()
        $sec = [math]::Round($sw.Elapsed.TotalSeconds, 1)
        if ($failed.Count -eq 0) {
            Write-Host "SUMMARY: [PASS] scripts/lint.ps1 (ruff, black, mypy, bandit, pip-audit) in ${sec}s"
            exit 0
        }
        Write-Host "SUMMARY: [FAIL] scripts/lint.ps1 failed [$($failed -join ', ')] in ${sec}s"
        exit 1
    } else {
        docker compose --profile test run --rm --no-deps test sh scripts/lint
        exit $LASTEXITCODE
    }
} finally {
    Pop-Location
}
