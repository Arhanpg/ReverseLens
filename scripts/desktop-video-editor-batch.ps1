[CmdletBinding()]
param(
    [string[]]$Applications = @("capcut", "filmora", "openshot", "shotcut", "kdenlive"),
    [ValidateRange(1, 60)]
    [int]$DurationSeconds = 60,
    [switch]$KeepApplicationInstalled,
    [switch]$PreinstalledOnly,
    [switch]$CaptureProcmon,
    [switch]$NonInteractive
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$runnerPath = Join-Path $repoRoot "desktop-runner"
$reportRoot = Join-Path $repoRoot "desktop-reports"
$null = New-Item -ItemType Directory -Force -Path $reportRoot

$pythonExe = if (Get-Command py -ErrorAction SilentlyContinue) {
    "py"
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    "python"
} else {
    throw "Python 3.10+ is required. Install Python and retry."
}

$env:PYTHONPATH = if ($env:PYTHONPATH) {
    "$runnerPath;$env:PYTHONPATH"
} else {
    $runnerPath
}

# Preserve a baseline of the package inventory before this batch changes anything.
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$baselinePath = Join-Path $reportRoot "winget-list-before-$stamp.txt"
if (Get-Command winget -ErrorAction SilentlyContinue) {
    & winget list 2>&1 | Out-File -FilePath $baselinePath -Encoding utf8
} else {
    Write-Warning "WinGet is not available. Only already-installed targets can be inspected."
}

# Fail fast on a malformed registry/profile before installing any application.
& $pythonExe -m reverselens_desktop validate-registry
if ($LASTEXITCODE -ne 0) {
    throw "ReverseLens registry/profile validation failed. No application run was started."
}

$results = [System.Collections.Generic.List[object]]::new()

foreach ($app in $Applications) {
    if ([string]::IsNullOrWhiteSpace($app)) {
        continue
    }

    Write-Host ""
    Write-Host ("=" * 72)
    Write-Host "ReverseLens video-editor audit: $app"
    Write-Host "Duration: $DurationSeconds seconds"
    Write-Host "Install missing WinGet target: $(-not $PreinstalledOnly)"
    Write-Host "Keep newly installed app after this run: $KeepApplicationInstalled"
    Write-Host ("=" * 72)
    Write-Host "Close unrelated windows. Keep this application closed until ReverseLens launches it."
    Write-Host "At the ReverseLens prompt, open a disposable synthetic project and press Enter."

    $runArgs = @(
        "-m", "reverselens_desktop", "run",
        "--app", $app,
        "--out", $reportRoot,
        "--duration", [string]$DurationSeconds
    )

    if (-not $PreinstalledOnly) { $runArgs += "--install-if-missing" }
    if ($KeepApplicationInstalled) { $runArgs += "--keep" }
    if ($PreinstalledOnly) { $runArgs += "--preinstalled-only" }
    if ($CaptureProcmon) { $runArgs += "--procmon" }
    if ($NonInteractive) { $runArgs += "--non-interactive" }

    $started = Get-Date
    & $pythonExe @runArgs
    $exitCode = $LASTEXITCODE
    $finished = Get-Date

    $manifestPath = $null
    $manifest = $null
    $appOutput = Join-Path $reportRoot $app
    if (Test-Path $appOutput) {
        $manifestFile = Get-ChildItem -Path $appOutput -Filter "manifest.json" -File -Recurse -ErrorAction SilentlyContinue |
            Where-Object { $_.LastWriteTime -ge $started.AddSeconds(-2) } |
            Sort-Object LastWriteTime -Descending |
            Select-Object -First 1
        if ($manifestFile) {
            $manifestPath = $manifestFile.FullName
            try {
                $manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
            } catch {
                Write-Warning "Could not parse the session manifest for $app. Preserve the session folder for review."
            }
        }
    }

    $cleanupStatus = if ($manifest -and $manifest.cleanup_result) {
        $manifest.cleanup_result.status
    } else {
        "not_recorded"
    }

    $results.Add([pscustomobject]@{
        application_id = $app
        started_at = $started.ToString("o")
        finished_at = $finished.ToString("o")
        duration_seconds = [math]::Round(($finished - $started).TotalSeconds, 1)
        process_exit_code = $exitCode
        run_status = if ($exitCode -eq 0) { "completed" } else { "needs_review" }
        session_id = if ($manifest) { $manifest.session_id } else { $null }
        analysis_status = if ($manifest) { $manifest.overall_status } else { "no_manifest" }
        installed_by_runner = if ($manifest) { $manifest.installed_by_runner } else { $null }
        installation_state_before = if ($manifest) { $manifest.installation_state_before } else { "not_recorded" }
        cleanup_status = $cleanupStatus
        session_manifest = $manifestPath
        report_root = $reportRoot
    })

    if ($exitCode -ne 0) {
        Write-Warning "ReverseLens returned exit code $exitCode for $app. Review its session manifest and reports before retrying."
    }
}

$summaryPath = Join-Path $reportRoot "video-editor-batch-$stamp.csv"
$results | Export-Csv -Path $summaryPath -NoTypeInformation -Encoding utf8

Write-Host ""
Write-Host "Batch summary: $summaryPath"
Write-Host "Before deleting anything, inspect each session manifest's installed_by_runner, installation_state_before and cleanup_result fields."
Write-Host "Pre-existing packages are not removed. A kept install is not automatically owned by later sessions."

if (@($results | Where-Object { $_.process_exit_code -ne 0 }).Count -gt 0) {
    exit 1
}
exit 0
