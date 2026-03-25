$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$python = & (Join-Path $PSScriptRoot "Resolve-NTPython.ps1")
$port = if ($env:NT_DASHBOARD_PORT) { [int]$env:NT_DASHBOARD_PORT } else { 8050 }

if (-not (Test-Path $python)) {
    throw "Python environment not found: $python"
}

Set-Location $root
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue

$liveFlag = ""
if ($env:NT_DASHBOARD_LIVE_ENABLED) {
    $liveFlag = $env:NT_DASHBOARD_LIVE_ENABLED.ToLowerInvariant()
}
$liveEnabled = @("1", "true", "yes", "on") -contains $liveFlag

if ($liveEnabled) {
    & $python -m uvicorn market_dashboard.app.main:app --host 127.0.0.1 --port $port
} else {
    & $python -m uvicorn market_dashboard.app.main:app --host 127.0.0.1 --port $port --reload
}
