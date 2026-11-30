param(
  [string]$Root = "",
  [string]$Jobs = "",
  [string]$Date = (Get-Date -Format "yyyy-MM-dd"),
  [string]$Refresh = ""
)
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Run scripts/setup.ps1 first." }
if (-not $Root) { $Root = Join-Path $ProjectRoot ".local\workflow" }
$Root = [System.IO.Path]::GetFullPath($Root)
if ($Jobs) { $Jobs = [System.IO.Path]::GetFullPath($Jobs) }
Push-Location "$ProjectRoot\backend"
try {
  if (-not (Test-Path (Join-Path $Root "candidate.json"))) {
    & $Python -m app.job_workflow --root $Root init
    if ($LASTEXITCODE -ne 0) { throw "Workflow initialization failed." }
  }
  if (-not $Jobs) { $Jobs = Join-Path $Root "intake\sample.json" }
  & $Python -m app.job_workflow --root $Root validate --jobs $Jobs
  if ($LASTEXITCODE -ne 0) { throw "Workflow input validation failed." }
  $Arguments = @("-m", "app.job_workflow", "--root", $Root, "intake", $Jobs, "--date", $Date)
  if ($Refresh) { $Arguments += @("--refresh", $Refresh) }
  & $Python @Arguments
  if ($LASTEXITCODE -ne 0) { throw "Resume generation failed; check the queue report." }
} finally {
  Pop-Location
}
