$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    if ($env:HALFTRUTH_RUNNER -eq "local" -and (Test-Path ".venv/Scripts/python.exe")) {
        $env:DATABASE_URL = if ($env:DATABASE_URL) { $env:DATABASE_URL } else { "sqlite:///:memory:" }
        $env:REDIS_URL = if ($env:REDIS_URL) { $env:REDIS_URL } else { "memory://" }
        $env:USE_IN_MEMORY_CHANNEL_LAYER = "1"
        & .venv/Scripts/python.exe -m pytest tests/architecture/ -v --tb=short
        $code = $LASTEXITCODE
        $sw.Stop()
        $sec = [math]::Round($sw.Elapsed.TotalSeconds, 1)
        if ($code -eq 0) {
            Write-Host "SUMMARY: [PASS] scripts/arch.ps1 completed in ${sec}s"
            exit 0
        }
        Write-Host "SUMMARY: [FAIL] scripts/arch.ps1 failed in ${sec}s"
        exit $code
    } else {
        docker compose --profile test run --rm --no-deps test sh scripts/arch
        exit $LASTEXITCODE
    }
} finally {
    Pop-Location
}
