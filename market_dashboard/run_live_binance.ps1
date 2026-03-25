$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$python = & (Join-Path $PSScriptRoot "Resolve-NTPython.ps1")
$port = if ($env:NT_DASHBOARD_PORT) { [int]$env:NT_DASHBOARD_PORT } else { 8050 }
$eventPath = Join-Path $PSScriptRoot "runtime\live_bridge\events.jsonl"
$eventDir = Split-Path -Parent $eventPath
$stdoutLog = Join-Path $eventDir "binance_bridge.stdout.log"
$stderrLog = Join-Path $eventDir "binance_bridge.stderr.log"

New-Item -ItemType Directory -Force -Path $eventDir | Out-Null
Remove-Item $eventPath -ErrorAction SilentlyContinue
Remove-Item $stdoutLog -ErrorAction SilentlyContinue
Remove-Item $stderrLog -ErrorAction SilentlyContinue

if (-not $env:NT_DASHBOARD_LIVE_SYMBOL) {
    $env:NT_DASHBOARD_LIVE_SYMBOL = "BTCUSDT-PERP"
}

if ($env:NT_DASHBOARD_BINANCE_SYMBOL) {
    $env:NT_DASHBOARD_LIVE_SYMBOL = $env:NT_DASHBOARD_BINANCE_SYMBOL
}

$env:NT_DASHBOARD_LIVE_VENUE = "BINANCE"

if ($env:NT_DASHBOARD_LIVE_SYMBOL -match "\.") {
    $env:NT_DASHBOARD_LIVE_SYMBOL = "BTCUSDT-PERP"
}

$env:NT_DASHBOARD_LIVE_ENABLED = "true"
$env:NT_DASHBOARD_LIVE_PROVIDER = "binance-public"
$env:NT_DASHBOARD_LIVE_BAR_TYPE = "$($env:NT_DASHBOARD_LIVE_SYMBOL).$($env:NT_DASHBOARD_LIVE_VENUE)-1-MINUTE-LAST-EXTERNAL"
$env:NT_DASHBOARD_LIVE_EVENT_PATH = $eventPath

Set-Location $root

$bridgeProcess = Start-Process `
    -FilePath $python `
    -ArgumentList @("-u", "-m", "market_dashboard.tools.nt_live_bridge_binance") `
    -WorkingDirectory $root `
    -RedirectStandardOutput $stdoutLog `
    -RedirectStandardError $stderrLog `
    -PassThru

try {
    & $python -m uvicorn market_dashboard.app.main:app --host 127.0.0.1 --port $port
} finally {
    if ($bridgeProcess -and -not $bridgeProcess.HasExited) {
        Stop-Process -Id $bridgeProcess.Id -Force
    }
}
