[CmdletBinding()]
param(
    [switch]$InstallILSpy,
    [switch]$InstallElectronAsar,
    [switch]$InstallPyLingual
)
$ErrorActionPreference = "Stop"

function Get-CommandPath([string]$Name) {
    $command = Get-Command $Name -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    return $null
}

Write-Host "ReverseLens source-recovery tool setup" -ForegroundColor Cyan

if ($InstallILSpy) {
    $dotnetCmd = Get-CommandPath "dotnet"
    $dotnetSdks = if ($dotnetCmd) { (& $dotnetCmd --list-sdks 2>$null | Out-String).Trim() } else { "" }
    if (-not $dotnetCmd -or -not $dotnetSdks) {
        Write-Warning ".NET SDK is missing (only runtime or no dotnet found). Install a .NET SDK, then rerun with -InstallILSpy."
    } elseif (Get-CommandPath "ilspycmd") {
        Write-Host "ILSpyCmd already available."
    } else {
        dotnet tool install --global ilspycmd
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
            git clone https://github.com/syssec-utd/pylingual $repoPath
            if ($LASTEXITCODE -ne 0) { throw "PyLingual repository clone failed." }
        } else {
            Write-Host "Using existing PyLingual checkout at $repoPath"
        }
        uv tool install $repoPath
        if ($LASTEXITCODE -ne 0) { throw "PyLingual uv tool installation failed." }
        $uvToolBin = (& uv tool dir --bin 2>$null | Out-String).Trim()
        if ($uvToolBin -and (Test-Path $uvToolBin)) {
            $env:PATH = "$uvToolBin;$env:PATH"
        }
    }
}

Write-Host ""
Write-Host "Tool status:" -ForegroundColor Cyan
$names = @(
    "ilspycmd", "jadx", "asar", "pycdc", "pylingual", "pyinstxtractor-ng",
    "apktool", "reko", "java", "uv", "rizin", "diec", "floss", "capa",
    "analyzeHeadless"
)
foreach ($name in $names) {
    $path = Get-CommandPath $name
    if ($path) { Write-Host ("  {0}: {1}" -f $name, $path) }
    else { Write-Host ("  {0}: not found (optional)" -f $name) }
}

Write-Host ""
Write-Host "For Vineflower/CFR/Procyon set REVERSE_LENS_VINEFLOWER_JAR, REVERSE_LENS_CFR_JAR and REVERSE_LENS_PROCYON_JAR."
Write-Host "For angr install the desktop-runner native-analysis extra in an isolated Python environment."
Write-Host "For Ghidra set GHIDRA_HOME. Rizin pseudocode also requires rz-ghidra."
Write-Host "Apktool and Reko are installed from their official upstream packages; configure their CLI commands on PATH."
Write-Host "No third-party binary is silently downloaded by this script. PyLingual is installed only when -InstallPyLingual is explicitly passed."
