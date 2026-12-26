[CmdletBinding()]
param(
  [Parameter(Mandatory=$false)]
  [string]$App,
  [switch]$List,
  [string]$Category,
  [int]$DurationSeconds = 12,
  [switch]$CaptureProcmon,
  [switch]$KeepApplicationInstalled,
  [switch]$PreinstalledOnly,
  [switch]$InstallIfMissing,
  [switch]$NonInteractive,
  [switch]$Help
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$runnerPath = Join-Path $repoRoot "desktop-runner"

# Ensure Python can locate the local desktop-runner package even if not editable-installed yet.
$pythonExe = if (Get-Command py -ErrorAction SilentlyContinue) { "py" } elseif (Get-Command python -ErrorAction SilentlyContinue) { "python" } else {
  throw "Python 3.10+ is required. Install Python and retry."
}
$env:PYTHONPATH = if ($env:PYTHONPATH) { "$runnerPath;$env:PYTHONPATH" } else { $runnerPath }

if ($Help -or (-not $List -and [string]::IsNullOrWhiteSpace($App))) {
  Write-Host "ReverseLens Universal Desktop App Lab (registry-driven)"
  Write-Host ""
  Write-Host "Usage:"
  Write-Host "  .\scripts\desktop-app-lab.ps1 -List [-Category <category>]"
  Write-Host "  .\scripts\desktop-app-lab.ps1 -App <application-id> [options]"
  Write-Host ""
  Write-Host "Options:"
  Write-Host "  -DurationSeconds <1..180>   Recording/Procmon duration (default: 12)"
  Write-Host "  -CaptureProcmon             Opt into bounded Procmon capture (Windows 11+)"
  Write-Host "  -KeepApplicationInstalled   Do not uninstall a newly installed package"
  Write-Host "  -PreinstalledOnly           Never invoke WinGet install/uninstall"
  Write-Host "  -InstallIfMissing           Install verified WinGet package if missing"
  Write-Host "  -NonInteractive             Do not wait for Enter prompt"
  Write-Host "  -Help                       Show this help"
  exit $(if ($Help) { 0 } else { 2 })
}

if ($List) {
  $listArgs = @("-m", "reverselens_desktop", "list")
  if (-not [string]::IsNullOrWhiteSpace($Category)) {
    $listArgs += @("--category", $Category)
  }
  & $pythonExe @listArgs
  exit $LASTEXITCODE
}

if ($DurationSeconds -lt 1 -or $DurationSeconds -gt 180) {
  throw "DurationSeconds must be between 1 and 180."
}

$outRoot = Join-Path $repoRoot "desktop-reports"
$runArgs = @(
  "-m", "reverselens_desktop", "run",
  "--app", $App,
  "--out", $outRoot,
  "--duration", [string]$DurationSeconds
)
if ($CaptureProcmon) { $runArgs += "--procmon" }
if ($KeepApplicationInstalled) { $runArgs += "--keep" }
if ($PreinstalledOnly) { $runArgs += "--preinstalled-only" }
if ($InstallIfMissing) { $runArgs += "--install-if-missing" }
if ($NonInteractive) { $runArgs += "--non-interactive" }

& $pythonExe @runArgs
exit $LASTEXITCODE
