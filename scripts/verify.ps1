param(
    [switch]$Fast
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
    if ($env:HALFTRUTH_RUNNER -eq "local" -and (Test-Path ".venv/Scripts/python.exe")) {
        $env:DATABASE_URL = if ($env:DATABASE_URL) { $env:DATABASE_URL } else { "sqlite:///:memory:" }
        $env:REDIS_URL = if ($env:REDIS_URL) { $env:REDIS_URL } else { "memory://" }
        $env:USE_IN_MEMORY_CHANNEL_LAYER = "1"
        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        $rows = @()
        $failed = 0

        function Invoke-Gate([string]$Name, [scriptblock]$Cmd) {
            $gSw = [System.Diagnostics.Stopwatch]::StartNew()
            & $Cmd
            $ok = ($LASTEXITCODE -eq 0)
            $gSw.Stop()
            $script:rows += [pscustomobject]@{ Gate = $Name; Status = $(if ($ok) { "PASS" } else { "FAIL" }); Time = "$([math]::Round($gSw.Elapsed.TotalSeconds, 1))s" }
            if (-not $ok) { $script:failed = 1 }
        }

        Invoke-Gate "docs-check" { & .venv/Scripts/python.exe scripts/docs_check.py }
        Invoke-Gate "arch" { & .venv/Scripts/python.exe -m pytest tests/architecture/ -q --tb=short }
        Invoke-Gate "ruff" { & .venv/Scripts/python.exe -m ruff check . }
        Invoke-Gate "mypy" { & .venv/Scripts/python.exe -m mypy apps config }
        Invoke-Gate "django-check" { & .venv/Scripts/python.exe manage.py check }
        Invoke-Gate "migrations-check" { & .venv/Scripts/python.exe manage.py makemigrations --check --dry-run }
        Invoke-Gate "golden" { & .venv/Scripts/python.exe -m pytest tests/golden/ tests/docs/ -q --tb=short }
        Invoke-Gate "node-tests" { & npm test }

        if (-not $Fast) {
            Invoke-Gate "black-check" { & .venv/Scripts/python.exe -m black --check . }
            Invoke-Gate "bandit" { & .venv/Scripts/python.exe -m bandit -r apps config -c .bandit -q }
            Invoke-Gate "verify-replay-all" { & .venv/Scripts/python.exe manage.py verify_replay --all --json }
        }

        $sw.Stop()
        $rows | Format-Table -AutoSize
        $sec = [math]::Round($sw.Elapsed.TotalSeconds, 1)
        if ($failed -eq 0) {
            Write-Host "SUMMARY: [PASS] scripts/verify.ps1 all gates green in ${sec}s"
            exit 0
        }
        Write-Host "SUMMARY: [FAIL] scripts/verify.ps1 failed in ${sec}s"
        exit 1
    } else {
        $arg = if ($Fast) { "--fast" } else { "" }
        if ($arg) {
            docker compose --profile test run --rm test sh scripts/verify --fast
        } else {
            docker compose --profile test run --rm test sh scripts/verify
        }
        exit $LASTEXITCODE
    }
} finally {
    Pop-Location
}
