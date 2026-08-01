$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$env:TEMP = Join-Path $projectRoot ".tmp"
$env:TMP = Join-Path $projectRoot ".tmp"
$env:npm_config_cache = Join-Path $projectRoot ".cache\npm"

Push-Location (Join-Path $projectRoot "frontend")
try {
    & npm.cmd run dev
}
finally {
    Pop-Location
}

