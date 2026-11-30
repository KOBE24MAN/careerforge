param(
  [string]$Config = "examples\workflow\scout_config.json",
  [string]$Out = ".local\scout",
  [string]$Csv = "",
  [string]$Date = (Get-Date -Format "yyyy-MM-dd")
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Run scripts/setup.ps1 first." }

function Resolve-FromRoot([string]$PathValue) {
  if ([System.IO.Path]::IsPathRooted($PathValue)) { return $PathValue }
  return Join-Path $ProjectRoot $PathValue
}

$ConfigPath = Resolve-FromRoot $Config
$OutPath = Resolve-FromRoot $Out
$ArgsList = @("-m", "app.job_scout", "run", "--config", $ConfigPath, "--out", $OutPath, "--date", $Date)
if ($Csv) {
  $ArgsList += @("--csv", (Resolve-FromRoot $Csv))
}

Set-Location (Join-Path $ProjectRoot "backend")
& $Python @ArgsList
if ($LASTEXITCODE -ne 0) { throw "Job scout failed." }
Write-Host "Daily report written to $(Join-Path $OutPath 'daily_report.md')" -ForegroundColor Green
