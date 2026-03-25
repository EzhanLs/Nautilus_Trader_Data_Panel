$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$python = & (Join-Path $PSScriptRoot "Resolve-NTPython.ps1")
$port = if ($env:NT_DASHBOARD_PORT) { [int]$env:NT_DASHBOARD_PORT } else { 8050 }
$eventPath = Join-Path $PSScriptRoot "runtime\live_bridge\events.jsonl"
$eventDir = Split-Path -Parent $eventPath
$stdoutLog = Join-Path $eventDir "demo_feed.stdout.log"
$stderrLog = Join-Path $eventDir "demo_feed.stderr.log"

New-Item -ItemType Directory -Force -Path $eventDir | Out-Null
Remove-Item $eventPath -ErrorAction SilentlyContinue
Remove-Item $stdoutLog -ErrorAction SilentlyContinue
Remove-Item $stderrLog -ErrorAction SilentlyContinue

$env:NT_DASHBOARD_LIVE_ENABLED = "true"
$env:NT_DASHBOARD_LIVE_PROVIDER = "nt-demo"
$env:NT_DASHBOARD_LIVE_SYMBOL = "EURUSD"
$env:NT_DASHBOARD_LIVE_VENUE = "SIM"
$env:NT_DASHBOARD_LIVE_BAR_TYPE = "EURUSD.SIM-1-MINUTE-LAST-EXTERNAL"
$env:NT_DASHBOARD_LIVE_EVENT_PATH = $eventPath

Set-Location $root

$demoProcess = Start-Process `
    -FilePath $python `
    -ArgumentList @("-u", "-m", "market_dashboard.tools.demo_live_feed") `
    -WorkingDirectory $root `
    -RedirectStandardOutput $stdoutLog `
    -RedirectStandardError $stderrLog `
    -PassThru

try {
    & $python -m uvicorn market_dashboard.app.main:app --host 127.0.0.1 --port $port
} finally {
    if ($demoProcess -and -not $demoProcess.HasExited) {
        Stop-Process -Id $demoProcess.Id -Force
    }
}
