$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot

$candidates = @(
    $env:NT_PYTHON,
    (Join-Path $root "NautilusTrader_main\nautilus_trader\.venv\Scripts\python.exe"),
    "C:\Users\user\miniconda3\envs\NautilusTrader\python.exe"
) | Where-Object { $_ }

foreach ($candidate in $candidates) {
    if (Test-Path $candidate) {
        return $candidate
    }
}

$command = Get-Command python -ErrorAction SilentlyContinue
if ($command -and $command.Source) {
    return $command.Source
}

throw "No usable Python interpreter found. Set NT_PYTHON to your NautilusTrader Python path."
