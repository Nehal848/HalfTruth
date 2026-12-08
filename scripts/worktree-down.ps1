param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$Name
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
    $slug = ($Name.ToLower() -replace '[^a-z0-9-]', '')
    if ($slug.Length -gt 24) { $slug = $slug.Substring(0, 24) }
    $env:COMPOSE_PROJECT_NAME = "halftruth-$slug"
    docker compose --profile observability --profile test --profile e2e down -v
    Write-Host "WORKTREE REMOVED: project=$($env:COMPOSE_PROJECT_NAME)"
} finally {
    Pop-Location
}
