[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)]
  [ValidateSet("CapCut","Filmora","Blender")]
  [string]$App,
  [int]$DurationSeconds = 12,
  [switch]$CaptureProcmon,
  [switch]$KeepApplicationInstalled
)

$ErrorActionPreference = "Stop"
$packages = @{
  "CapCut"  = @{ Id = "ByteDance.CapCut"; Process = "CapCut" }
  "Filmora" = @{ Id = "Wondershare.Filmora"; Process = "Filmora" }
  "Blender" = @{ Id = "BlenderFoundation.Blender"; Process = "blender" }
}
$package = $packages[$App]
$repoRoot = Split-Path -Parent $PSScriptRoot
$out = Join-Path $repoRoot ("desktop-reports\" + $App.ToLowerInvariant())
New-Item -ItemType Directory -Force -Path $out | Out-Null

if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
  throw "winget is unavailable. Install or update App Installer, then retry."
}
$wasInstalled = $false
$installedByThisRun = $false
try {
  $list = winget list --id $package.Id --exact --accept-source-agreements 2>&1 | Out-String
  if ($LASTEXITCODE -eq 0 -and $list -match [regex]::Escape($package.Id)) {
    $wasInstalled = $true
  }

  if (-not $wasInstalled) {
    winget install --id $package.Id --exact --source winget --accept-source-agreements --accept-package-agreements --disable-interactivity
    if ($LASTEXITCODE -ne 0) { throw "winget install failed for $($package.Id)." }
    $installedByThisRun = $true
  }

  winget install --id Microsoft.WinAppCLI --exact --source winget --accept-source-agreements --accept-package-agreements --disable-interactivity
  if ($LASTEXITCODE -ne 0) { throw "WinApp CLI installation failed." }

  py -m pip install -e (Join-Path $repoRoot "desktop-runner")
  if ($LASTEXITCODE -ne 0) { throw "Desktop runner Python dependencies failed to install." }

  if ($CaptureProcmon) {
    if ([Environment]::OSVersion.Version.Build -lt 22000) {
      Write-Warning "Current Procmon 4.21 is documented for Windows 11 build 22000+. This Windows build will skip Procmon."
    } else {
      winget install --id Microsoft.Sysinternals.ProcessMonitor --exact --accept-source-agreements --accept-package-agreements --disable-interactivity
      if ($LASTEXITCODE -ne 0) { throw "Procmon installation failed." }
    }
  }

  Write-Host "Package: $($package.Id)"
  Write-Host "Installed by this script: $installedByThisRun"
  Write-Host "Launch $App and open a disposable sample project."
  Read-Host "When the app is open and ready, press Enter"
  $runnerArgs = @("-m","reverselens_desktop","inspect","--app",$App,"--process",$package.Process,"--out",$out,"--duration",[string]([Math]::Max(1,[Math]::Min(60,$DurationSeconds))))
  if ($CaptureProcmon -and [Environment]::OSVersion.Version.Build -ge 22000) { $runnerArgs += "--procmon" }
  py @runnerArgs
  if ($LASTEXITCODE -ne 0) { throw "Desktop inspection did not complete successfully. See $out." }
  Write-Host "Evidence saved to: $out"
}
finally {
  if ($installedByThisRun -and -not $KeepApplicationInstalled) {
    Write-Host "Close the test application and any save/prompt dialogs before uninstall."
    Read-Host "After closing $App, press Enter to remove the package installed by this run"
    Write-Host "Removing only the application package installed by this test..."
    winget uninstall --id $package.Id --exact --disable-interactivity
    if ($LASTEXITCODE -ne 0) { Write-Warning "Automatic uninstall failed. Run winget uninstall --id $($package.Id) --exact" }
  } elseif ($wasInstalled -or $KeepApplicationInstalled) {
    Write-Host "Leaving the application installed because it existed before this run or KeepApplicationInstalled was selected."
  }
}
