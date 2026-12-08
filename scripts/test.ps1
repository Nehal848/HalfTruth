param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    if ($env:HALFTRUTH_RUNNER -eq "local" -and (Test-Path ".venv/Scripts/python.exe")) {
        $env:DATABASE_URL = if ($env:DATABASE_URL) { $env:DATABASE_URL } else { "sqlite:///:memory:" }
        $env:REDIS_URL = if ($env:REDIS_URL) { $env:REDIS_URL } else { "memory://" }
        $env:USE_IN_MEMORY_CHANNEL_LAYER = "1"
        $pyArgs = if ($ExtraArgs.Count -gt 0) { $ExtraArgs } else { @("tests/", "-m", "not slow and not e2e and not chaos", "--tb=short") }
        & .venv/Scripts/python.exe -m pytest @pyArgs
        $pyCode = $LASTEXITCODE
        & npm test
        $jsCode = $LASTEXITCODE
        $sw.Stop()
        $sec = [math]::Round($sw.Elapsed.TotalSeconds, 1)
        if ($pyCode -eq 0 -and $jsCode -eq 0) {
            Write-Host "SUMMARY: [PASS] scripts/test.ps1 completed in ${sec}s"
            exit 0
        }
        Write-Host "SUMMARY: [FAIL] scripts/test.ps1 failed in ${sec}s"
        exit 1
    } else {
        $joined = if ($ExtraArgs.Count -gt 0) { $ExtraArgs -join " " } else { "" }
        if ($joined) {
            docker compose --profile test run --rm test sh scripts/test $joined
        } else {
            docker compose --profile test run --rm test sh scripts/test
        }
        $code = $LASTEXITCODE
        $sw.Stop()
        $sec = [math]::Round($sw.Elapsed.TotalSeconds, 1)
        if ($code -ne 0) {
            Write-Host "SUMMARY: [FAIL] scripts/test.ps1 failed via Docker in ${sec}s"
            exit $code
        }
        exit 0
    }
} finally {
    Pop-Location
}
