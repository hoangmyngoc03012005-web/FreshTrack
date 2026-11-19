# Runs the automated checks for the backend and the frontend build.
# Failures are detected through $LASTEXITCODE: in PowerShell 5.1, "Stop" would
# turn harmless stderr notices from native tools into terminating errors.
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

Push-Location -LiteralPath $root
try {
    Write-Host "[1/2] Backend tests"
    & $python -m pytest -v
    if ($LASTEXITCODE -ne 0) { throw "Backend tests failed" }
} finally {
    Pop-Location
}

Push-Location -LiteralPath (Join-Path $root "frontend")
try {
    Write-Host "[2/2] Frontend type check and build"
    & npm.cmd run build
    if ($LASTEXITCODE -ne 0) { throw "Frontend build failed" }
} finally {
    Pop-Location
}

Write-Host "All checks passed."
