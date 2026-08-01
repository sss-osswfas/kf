$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$env:TEMP = Join-Path $projectRoot ".tmp"
$env:TMP = Join-Path $projectRoot ".tmp"

Push-Location (Join-Path $projectRoot "backend")
try {
    & (Join-Path $projectRoot ".venv\Scripts\python.exe") -m uvicorn app.main:app --host 127.0.0.1 --port 8011
}
finally {
    Pop-Location
}
