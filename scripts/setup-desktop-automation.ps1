[CmdletBinding()]
param(
    [switch]$InstallWinAppCli,
    [switch]$InstallTesseract,
    [switch]$InstallIlSpy,
    [switch]$InstallMediaTools
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$runnerPath = Join-Path $repoRoot "desktop-runner"

function Get-CommandPath([string]$Name) {
    $command = Get-Command $Name -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    return $null
}

function Invoke-VerifiedWinGetInstall(
    [string]$PackageId,
    [string]$ExpectedPublisher,
    [string]$Source = "winget"
) {
    $showOutput = & winget show --id $PackageId --exact --source $Source 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) {
        throw "WinGet could not verify $PackageId from $Source. Nothing was installed."
    }
    if ($showOutput -notmatch [regex]::Escape($ExpectedPublisher)) {
        throw "Publisher verification failed for $PackageId. Expected '$ExpectedPublisher'. Nothing was installed."
    }

    Write-Host "Verified $PackageId publisher: $ExpectedPublisher"
    & winget install --id $PackageId --exact --source $Source --accept-source-agreements --accept-package-agreements
    if ($LASTEXITCODE -ne 0) {
        throw "WinGet installation failed for $PackageId (exit $LASTEXITCODE)."
    }
}

# WinCore requires a supported Node 24.15+ or 26+ runtime and Appium 4.
$nodePath = Get-CommandPath "node"
$nodeVersionText = $null
if ($nodePath) {
    $nodeVersionText = (& node -p "process.versions.node" 2>$null | Out-String).Trim()
}
$nodeVersion = $null
if ($nodeVersionText -match '^\d+\.\d+\.\d+$') {
    $nodeVersion = [version]$nodeVersionText
}
$nodeSupported = $false
if ($nodeVersion) {
    $nodeSupported = (
        ($nodeVersion.Major -eq 24 -and $nodeVersion -ge [version]"24.15.0") -or
        ($nodeVersion.Major -ge 26)
    )
}

if (-not $nodeSupported) {
    if (-not (Get-CommandPath "winget")) {
        throw "Node.js 24.15+ is required. Install an official OpenJS Node.js LTS build and rerun this script."
    }
    Invoke-VerifiedWinGetInstall "OpenJS.NodeJS.LTS" "OpenJS Foundation"
    $env:PATH = [Environment]::GetEnvironmentVariable("PATH", "Machine") + ";" + [Environment]::GetEnvironmentVariable("PATH", "User")
    $nodeVersionText = (& node -p "process.versions.node" 2>$null | Out-String).Trim()
    if ($nodeVersionText -notmatch '^\d+\.\d+\.\d+$') {
        throw "Node.js was installed but cannot be found. Open a fresh PowerShell session and rerun setup."
    }
    $nodeVersion = [version]$nodeVersionText
    if (-not (($nodeVersion.Major -eq 24 -and $nodeVersion -ge [version]"24.15.0") -or $nodeVersion.Major -ge 26)) {
        throw "Installed Node.js $nodeVersionText does not satisfy WinCore's Node 24.15+ requirement."
    }
}

if (-not (Get-CommandPath "npm")) {
    throw "npm is missing from PATH. Repair the official Node.js installation and rerun setup."
}

Write-Host "Node.js $nodeVersionText is supported."

# Install Appium 4 and the open-source WinCore Windows desktop driver.
& npm install --global appium@latest
if ($LASTEXITCODE -ne 0) { throw "Appium installation failed." }

$appiumPath = Get-CommandPath "appium"
if (-not $appiumPath) {
    $env:PATH = [Environment]::GetEnvironmentVariable("PATH", "Machine") + ";" + [Environment]::GetEnvironmentVariable("PATH", "User")
    $appiumPath = Get-CommandPath "appium"
}
if (-not $appiumPath) { throw "Appium CLI is not on PATH. Open a new PowerShell session and rerun setup." }

$appiumVersionText = (& appium --version 2>&1 | Out-String).Trim()
if ($appiumVersionText -notmatch '^\s*4\.') {
    throw "Appium 4 is required by WinCore. Detected: $appiumVersionText"
}
& appium driver install wincore
if ($LASTEXITCODE -ne 0) { throw "Appium WinCore driver installation failed." }

$driverList = (& appium driver list --installed 2>&1 | Out-String)
if ($LASTEXITCODE -ne 0 -or $driverList -notmatch "(?i)wincore") {
    throw "Appium WinCore driver is not listed as installed."
}

# Install Python-side adapters. No large AI models or Ghidra archive are downloaded.
$extrasPath = "${runnerPath}[automation,static-analysis,webview,test]"
py -m pip install -e $extrasPath
if ($LASTEXITCODE -ne 0) { throw "ReverseLens Python desktop extras installation failed." }

if ($InstallWinAppCli) {
    Invoke-VerifiedWinGetInstall "Microsoft.winappcli" "Microsoft Corporation"
}
if ($InstallTesseract) {
    Invoke-VerifiedWinGetInstall "UB-Mannheim.TesseractOCR" "UB-Mannheim"
}
if ($InstallMediaTools) {
    # Gyan.FFmpeg is a portable WinGet package. Its current manifest declares
    # Publisher=Gyan and License=GPL-3.0; verify that before allowing install.
    Invoke-VerifiedWinGetInstall "Gyan.FFmpeg" "Gyan"
    $env:PATH = [Environment]::GetEnvironmentVariable("PATH", "Machine") + ";" +
                [Environment]::GetEnvironmentVariable("PATH", "User")
    if (-not (Get-CommandPath "ffmpeg") -or -not (Get-CommandPath "ffprobe")) {
        throw "FFmpeg package installed, but ffmpeg/ffprobe are not yet on PATH. Open a new PowerShell session and rerun setup."
    }
    Write-Warning "Gyan FFmpeg is GPL-3.0 licensed. Review its license/redistribution obligations before packaging or redistributing it."
}
if ($InstallIlSpy) {
    if (-not (Get-CommandPath "dotnet")) {
        throw ".NET SDK is required for ILSpyCmd. Install the official .NET SDK, then rerun -InstallIlSpy."
    }
    & dotnet tool install --global ilspycmd
    if ($LASTEXITCODE -ne 0) {
        & dotnet tool update --global ilspycmd
        if ($LASTEXITCODE -ne 0) { throw "ILSpyCmd global tool installation/update failed." }
    }
}

$env:PATH = [Environment]::GetEnvironmentVariable("PATH", "Machine") + ";" + [Environment]::GetEnvironmentVariable("PATH", "User")
Write-Host ""
Write-Host "Installed Appium:"
appium --version
Write-Host "Installed Appium drivers:"
appium driver list --installed
Write-Host ""
Write-Host "ReverseLens engine availability:"
$env:PYTHONPATH = if ($env:PYTHONPATH) { "$runnerPath;$env:PYTHONPATH" } else { $runnerPath }
py -m reverselens_desktop engines
Write-Host ""
Write-Host "ReverseLens host diagnostics:"
py -m reverselens_desktop doctor
Write-Host ""
Write-Host "Setup complete. Run this only on an unlocked, signed-in Windows desktop session."
