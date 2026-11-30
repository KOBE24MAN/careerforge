$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

if (-not (Test-Path ".venv")) {
  python -m venv .venv
  if ($LASTEXITCODE -ne 0) { throw "Virtual environment creation failed." }
}
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed." }
& ".\.venv\Scripts\python.exe" -m pip install -r ".\backend\requirements-dev.txt"
if ($LASTEXITCODE -ne 0) { throw "Backend dependency installation failed." }
npm ci
if ($LASTEXITCODE -ne 0) { throw "Frontend dependency installation failed." }
Write-Host "CareerForge dependencies installed." -ForegroundColor Green
