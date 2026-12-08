param(
    [Parameter(Position = 0)]
    [string]$Name = "mid_game"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
    if ($env:HALFTRUTH_RUNNER -eq "local" -and (Test-Path ".venv/Scripts/python.exe")) {
        $env:DATABASE_URL = if ($env:DATABASE_URL) { $env:DATABASE_URL } else { "sqlite:///d:/HalfTruth/local_dev.sqlite3" }
        $env:REDIS_URL = if ($env:REDIS_URL) { $env:REDIS_URL } else { "memory://" }
        $env:USE_IN_MEMORY_CHANNEL_LAYER = "1"
        & .venv/Scripts/python.exe scripts/scenario.py $Name
        exit $LASTEXITCODE
    } else {
        docker compose --profile test run --rm test sh scripts/scenario $Name
        exit $LASTEXITCODE
    }
} finally {
    Pop-Location
}
