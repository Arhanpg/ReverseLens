[CmdletBinding()]
param(
    [switch]$InstallILSpy,
    [switch]$InstallElectronAsar,
    [switch]$InstallPyLingual,
    [switch]$InstallJDK25,
    [switch]$InstallDotNet8,
    [switch]$InstallAngrVenv,
    [string]$ToolsRoot = "C:\Tools"
)
$ErrorActionPreference = "Stop"

function Get-CommandPath([string]$Name) {
    $command = Get-Command $Name -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    return $null
}

Write-Host "ReverseLens source-recovery tool setup (Phase 14)" -ForegroundColor Cyan

if ($InstallJDK25) {
    $winget = Get-CommandPath "winget"
    if (-not $winget) {
        Write-Warning "winget is missing. Install Eclipse Temurin JDK 25+ (required by Ghidra 12.2+) manually."
    } else {
        winget install --id EclipseAdoptium.Temurin.25.JDK --exact --source winget --accept-source-agreements --accept-package-agreements
        if ($LASTEXITCODE -ne 0) { Write-Warning "JDK 25 installation returned exit code $LASTEXITCODE." }
    }
}

if ($InstallDotNet8) {
    $winget = Get-CommandPath "winget"
    if (-not $winget) {
        Write-Warning "winget is missing. Install Microsoft .NET SDK 8+ manually."
    } else {
        winget install --id Microsoft.DotNet.SDK.8 --exact --source winget --accept-source-agreements --accept-package-agreements
        if ($LASTEXITCODE -ne 0) { Write-Warning ".NET SDK 8 installation returned exit code $LASTEXITCODE." }
    }
}

if ($InstallILSpy) {
    $dotnetCmd = Get-CommandPath "dotnet"
    $dotnetSdks = if ($dotnetCmd) { (& $dotnetCmd --list-sdks 2>$null | Out-String).Trim() } else { "" }
    if (-not $dotnetCmd -or -not $dotnetSdks) {
        Write-Warning ".NET SDK is missing (only runtime or no dotnet found). Run with -InstallDotNet8, then rerun with -InstallILSpy."
    } elseif (Get-CommandPath "ilspycmd") {
        Write-Host "ILSpyCmd already available."
    } else {
        $sdkMajors = @($dotnetSdks -split "`r?`n" | ForEach-Object {
            if ($_ -match '^(\d+)\.') { [int]$Matches[1] }
        })
        $hasNet9Plus = ($sdkMajors | Where-Object { $_ -ge 9 }).Count -gt 0
        if ($hasNet9Plus) {
            dotnet tool install --global ilspycmd
        } else {
            Write-Host "Detected .NET 8 SDK only; pinning ilspycmd to .NET 8-compatible 9.1.0.7988." -ForegroundColor Yellow
            dotnet tool install --global ilspycmd --version 9.1.0.7988
        }
        if ($LASTEXITCODE -ne 0) { throw "ILSpyCmd installation failed." }
    }
}

if ($InstallElectronAsar) {
    if (-not (Get-CommandPath "node") -or -not (Get-CommandPath "npm")) {
        Write-Warning "Node.js/npm is missing. Install Node.js, then rerun with -InstallElectronAsar."
    } elseif (Get-CommandPath "asar") {
        Write-Host "@electron/asar already available."
    } else {
        npm install --global @electron/asar
        if ($LASTEXITCODE -ne 0) { throw "@electron/asar installation failed." }
    }
}

if ($InstallPyLingual) {
    if (-not (Get-CommandPath "git") -or -not (Get-CommandPath "uv")) {
        Write-Warning "Git and uv are required. Install them, then rerun with -InstallPyLingual."
    } else {
        $toolRoot = Join-Path $env:LOCALAPPDATA "ReverseLens\tools"
        $repoPath = Join-Path $toolRoot "pylingual"
        New-Item -ItemType Directory -Force -Path $toolRoot | Out-Null
        if (-not (Test-Path (Join-Path $repoPath ".git"))) {
            git clone --depth 1 https://github.com/syssec-utd/pylingual $repoPath
            if ($LASTEXITCODE -ne 0) { throw "PyLingual repository clone failed." }
        } else {
            Write-Host "Using existing PyLingual checkout at $repoPath"
        }
        uv tool install --python 3.12 $repoPath
        if ($LASTEXITCODE -ne 0) { throw "PyLingual uv tool installation failed." }
        $uvToolBin = (& uv tool dir --bin 2>$null | Out-String).Trim()
        if ($uvToolBin -and (Test-Path $uvToolBin)) {
            $env:PATH = "$uvToolBin;$env:PATH"
        }
    }
}

if ($InstallAngrVenv) {
    if (-not (Get-CommandPath "uv")) {
        Write-Warning "uv is required to create the isolated Python 3.12 angr environment."
    } else {
        $venvPath = Join-Path $ToolsRoot "venv-angr"
        $desktopRunner = Join-Path (Split-Path $PSScriptRoot -Parent) "desktop-runner"
        uv venv --python 3.12 $venvPath
        if ($LASTEXITCODE -ne 0) { throw "Failed to create angr venv at $venvPath." }
        uv pip install --python (Join-Path $venvPath "Scripts\python.exe") angr
        if ($LASTEXITCODE -ne 0) { throw "Failed to install angr in $venvPath." }
        if (Test-Path $desktopRunner) {
            uv pip install --python (Join-Path $venvPath "Scripts\python.exe") -e "$desktopRunner[test]"
            if ($LASTEXITCODE -ne 0) { throw "Failed to install desktop-runner in $venvPath." }
        }
        Write-Host "angr venv ready: $(Join-Path $venvPath 'Scripts\python.exe')" -ForegroundColor Green
    }
}

Write-Host ""
Write-Host "Tool status:" -ForegroundColor Cyan
$names = @(
    "ilspycmd", "jadx", "asar", "pycdc", "pylingual", "pyinstxtractor-ng",
    "apktool", "reko", "java", "uv", "rizin", "diec", "floss", "capa",
    "analyzeHeadless", "dotnet"
)
foreach ($name in $names) {
    $path = Get-CommandPath $name
    if ($path) { Write-Host ("  {0}: {1}" -f $name, $path) }
    else { Write-Host ("  {0}: not found (optional)" -f $name) }
}

Write-Host ""
Write-Host "Required environment variables for JAR/Ghidra engines:"
Write-Host "  `$env:JAVA_HOME = '<path-to-jdk-25-plus>'  # required by Ghidra 12.2+"
Write-Host "  `$env:GHIDRA_HOME = '$ToolsRoot\ghidra\ghidra_12.2_PUBLIC'"
Write-Host "  `$env:REVERSE_LENS_VINEFLOWER_JAR = '$ToolsRoot\vineflower.jar'"
Write-Host "  `$env:REVERSE_LENS_CFR_JAR = '$ToolsRoot\cfr.jar'"
Write-Host "  `$env:REVERSE_LENS_PROCYON_JAR = '$ToolsRoot\procyon-decompiler.jar'"
Write-Host "For angr use '$ToolsRoot\venv-angr\Scripts\python.exe -m reverselens_desktop source-engines'."
Write-Host "Rizin pdg pseudocode also requires rz-ghidra (not bundled in the static Windows release)."
Write-Host "No unverified third-party binary is silently downloaded by this script."
