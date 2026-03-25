$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$exampleDir = Join-Path $root "NautilusTrader_main\nautilus_trader\examples\backtest\example_04_using_data_catalog"
$python = & (Join-Path $PSScriptRoot "Resolve-NTPython.ps1")

if (-not (Test-Path $exampleDir)) {
    throw "Example directory not found: $exampleDir"
}

Set-Location $exampleDir
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue

& $python .\run_example.py
