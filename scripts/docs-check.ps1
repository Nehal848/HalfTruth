$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
    if ($env:HALFTRUTH_RUNNER -eq "local" -and (Test-Path ".venv/Scripts/python.exe")) {
        & .venv/Scripts/python.exe scripts/docs_check.py
        exit $LASTEXITCODE
    } else {
        docker compose --profile test run --rm --no-deps test sh scripts/docs-check
        exit $LASTEXITCODE
    }
} finally {
    Pop-Location
}
