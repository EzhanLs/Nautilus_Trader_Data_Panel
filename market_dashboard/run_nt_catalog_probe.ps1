$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$python = & (Join-Path $PSScriptRoot "Resolve-NTPython.ps1")
$script = Join-Path $root "market_dashboard\tools\nt_catalog_probe.py"

if (-not (Test-Path $python)) {
    throw "Python environment not found: $python"
}

if (-not (Test-Path $script)) {
    throw "Probe script not found: $script"
}

Set-Location $root
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue

& $python -m market_dashboard.tools.nt_catalog_probe
