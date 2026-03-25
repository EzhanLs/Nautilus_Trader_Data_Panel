$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$python = & (Join-Path $PSScriptRoot "Resolve-NTPython.ps1")
Set-Location $root

if ($env:NT_PYTHONPATH) {
    $env:PYTHONPATH = $env:NT_PYTHONPATH
} else {
    Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
}

& $python @args
