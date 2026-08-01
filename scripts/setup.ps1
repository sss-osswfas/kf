$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$taskTemp = Join-Path $projectRoot ".tmp"
$pipCache = Join-Path $projectRoot ".cache\pip"
$npmCache = Join-Path $projectRoot ".cache\npm"

$env:TEMP = $taskTemp
$env:TMP = $taskTemp
$env:PIP_CACHE_DIR = $pipCache
$env:npm_config_cache = $npmCache
$env:npm_config_update_notifier = "false"
$env:npm_config_fund = "false"
$env:npm_config_audit = "false"

& (Join-Path $projectRoot ".venv\Scripts\python.exe") -m pip install -r (Join-Path $projectRoot "backend\requirements.txt")

Push-Location (Join-Path $projectRoot "frontend")
try {
    & npm.cmd install
}
finally {
    Pop-Location
}

