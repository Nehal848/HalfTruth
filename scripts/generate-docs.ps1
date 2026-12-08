param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

try {
    if ($env:HALFTRUTH_RUNNER -eq "local" -and (Test-Path ".venv/Scripts/python.exe")) {
        & .venv/Scripts/python.exe scripts/generate_docs.py @ExtraArgs
        exit $LASTEXITCODE
    } else {
        docker compose --profile test run --rm --no-deps test sh scripts/generate-docs
        exit $LASTEXITCODE
    }
} finally {
    Pop-Location
}
