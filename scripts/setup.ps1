# Installs the project's free dependencies inside the project folder only.
# Failures are detected through $LASTEXITCODE: in PowerShell 5.1, "Stop" would
# turn harmless stderr notices from pip and npm into terminating errors.
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python)) {
    Write-Host "[1/3] Creating Python virtual environment (.venv)"
    & python -m venv (Join-Path $root ".venv")
    if ($LASTEXITCODE -ne 0) { throw "Could not create .venv" }
}

Write-Host "[2/3] Installing backend packages"
& $python -m pip install -r (Join-Path $root "backend\requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Backend install failed" }

Write-Host "[3/3] Installing frontend packages"
Push-Location -LiteralPath (Join-Path $root "frontend")
try {
    & npm.cmd install
    if ($LASTEXITCODE -ne 0) { throw "Frontend install failed" }
} finally {
    Pop-Location
}

Write-Host "Done. Next: powershell -ExecutionPolicy Bypass -File scripts\check.ps1"
