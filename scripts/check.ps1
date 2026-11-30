$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot
npm run lint
if ($LASTEXITCODE -ne 0) { throw "Frontend lint failed." }
npm run typecheck
if ($LASTEXITCODE -ne 0) { throw "TypeScript check failed." }
npm test
if ($LASTEXITCODE -ne 0) { throw "Frontend build or smoke test failed." }
$Python = "$ProjectRoot\.venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Run scripts/setup.ps1 first." }
Set-Location "$ProjectRoot\backend"
& $Python -m ruff check app tests
if ($LASTEXITCODE -ne 0) { throw "Backend lint failed." }
& $Python -m pytest
if ($LASTEXITCODE -ne 0) { throw "Backend tests failed." }
Write-Host "All CareerForge checks passed." -ForegroundColor Green
