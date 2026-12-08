param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$Name,
    [switch]$Observability
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
    $slug = ($Name.ToLower() -replace '[^a-z0-9-]', '')
    if ($slug.Length -gt 24) { $slug = $slug.Substring(0, 24) }
    if (-not $slug) { throw "Invalid worktree name '$Name'" }

    $sum = 0
    foreach ($ch in $slug.ToCharArray()) { $sum = ($sum * 31 + [int]$ch) % 200 }
    $offset = $sum + 1

    $env:COMPOSE_PROJECT_NAME = "halftruth-$slug"
    $env:APP_PORT = [string](8100 + $offset)
    $env:POSTGRES_PORT = [string](5500 + $offset)
    $env:REDIS_PORT = [string](6400 + $offset)
    $env:PROMETHEUS_PORT = [string](9100 + $offset)
    $env:CSRF_TRUSTED_ORIGINS = "http://localhost:$($env:APP_PORT),http://127.0.0.1:$($env:APP_PORT)"

    if ($Observability) {
        docker compose --profile observability up -d --build
    } else {
        docker compose up -d --build
    }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "WORKTREE READY: project=$($env:COMPOSE_PROJECT_NAME) url=http://127.0.0.1:$($env:APP_PORT) postgres=$($env:POSTGRES_PORT) redis=$($env:REDIS_PORT)"
} finally {
    Pop-Location
}
