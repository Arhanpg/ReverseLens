[CmdletBinding()]
param(
    [switch]$InstallILSpy,
    [switch]$InstallElectronAsar
)
$ErrorActionPreference = "Stop"

function Get-CommandPath([string]$Name) {
    $command = Get-Command $Name -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    return $null
}

Write-Host "ReverseLens source-recovery tool setup" -ForegroundColor Cyan
if ($InstallILSpy) {
    if (-not (Get-CommandPath "dotnet")) {
        Write-Warning ".NET SDK is missing. Install it, then rerun with -InstallILSpy."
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
Write-Host ""
Write-Host "Tool status:" -ForegroundColor Cyan
foreach ($name in @("ilspycmd","jadx","asar","pycdc","java","rizin","diec","floss","capa","analyzeHeadless")) {
    $path = Get-CommandPath $name
    if ($path) { Write-Host ("  {0}: {1}" -f $name, $path) }
    else { Write-Host ("  {0}: not found (optional)" -f $name) }
}
Write-Host ""
Write-Host "For Vineflower/CFR set REVERSE_LENS_VINEFLOWER_JAR and REVERSE_LENS_CFR_JAR."
Write-Host "For Ghidra set GHIDRA_HOME. Rizin pseudocode also requires rz-ghidra."
Write-Host "No third-party binary is silently downloaded by this setup script."
