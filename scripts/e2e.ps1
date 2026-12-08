$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
    docker compose --profile e2e run --rm e2e sh scripts/e2e
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
