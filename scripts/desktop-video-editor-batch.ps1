[CmdletBinding()]
param(
    [string[]]$Applications = @("capcut", "filmora", "openshot", "shotcut", "kdenlive"),
    [ValidateRange(1, 60)]
    [int]$DurationSeconds = 30,
    [switch]$KeepApplicationInstalled,
    [switch]$PreinstalledOnly,
    [switch]$NoInstallIfMissing,
    [switch]$CaptureProcmon,
    [switch]$EnableWebView,
    [switch]$EnableGhidra,
    [switch]$StrictL3
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$runnerPath = Join-Path $repoRoot "desktop-runner"
$reportRoot = Join-Path $repoRoot "desktop-reports"
$scenarioRoot = Join-Path $runnerPath "config\generated_scenarios"
$null = New-Item -ItemType Directory -Force -Path $reportRoot

$pythonExe = if (Get-Command py -ErrorAction SilentlyContinue) {
    "py"
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    "python"
} else {
    throw "Python 3.10+ is required. Install Python and retry."
}
$env:PYTHONPATH = if ($env:PYTHONPATH) { "$runnerPath;$env:PYTHONPATH" } else { $runnerPath }

# Record pre-batch package state. ReverseLens still enforces same-session ownership
# before cleanup; this snapshot is an independent audit trail for AntiGravity.
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$baselinePath = Join-Path $reportRoot "winget-list-before-$stamp.txt"
if (Get-Command winget -ErrorAction SilentlyContinue) {
    & winget list 2>&1 | Out-File -FilePath $baselinePath -Encoding utf8
} else {
    Write-Warning "WinGet is not available. Only preinstalled-only tests can run."
}

& $pythonExe -m reverselens_desktop validate-registry
if ($LASTEXITCODE -ne 0) {
    throw "ReverseLens catalog, engine registry or test profiles are invalid. No application run was started."
}

$engineIds = @(
    "appium-wincore", "winapp-cli", "pywinauto", "pefile",
    "lief", "ilspycmd", "ffmpeg", "ffprobe", "tesseract-ocr", "playwright-cdp"
)
if ($CaptureProcmon) { $engineIds += "sysinternals-procmon" }
if ($EnableGhidra) { $engineIds += "ghidra-headless" }
$engineString = $engineIds -join ","

$results = [System.Collections.Generic.List[object]]::new()

foreach ($app in $Applications) {
    if ([string]::IsNullOrWhiteSpace($app)) { continue }

    Write-Host ""
    Write-Host ("=" * 72)
    Write-Host "ReverseLens autonomous desktop test: $app"
    Write-Host "Engines: $engineString"
    Write-Host "No manual Enter prompt is used. The app is launched and tested on disposable fixtures."
    Write-Host ("=" * 72)

    $runArgs = @(
        "-m", "reverselens_desktop", "auto-test",
        "--app", $app,
        "--out", $reportRoot,
        "--duration", [string]$DurationSeconds,
        "--engines", $engineString
    )
    $scenarioPath = Join-Path $scenarioRoot "$app.yaml"
    if (Test-Path $scenarioPath) { $runArgs += @("--scenario", $scenarioPath) }
    if ($PreinstalledOnly) { $runArgs += "--preinstalled-only" }
    elseif ($NoInstallIfMissing) { $runArgs += "--no-install-if-missing" }
    if ($KeepApplicationInstalled) { $runArgs += "--keep" }
    if ($EnableWebView) { $runArgs += "--webview" }
    if ($StrictL3) { $runArgs += "--strict-l3" }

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
                Write-Warning "Could not parse the session manifest for $app. Keep its session directory for review."
            }
        }
    }

    $workflow = if ($manifest) { $manifest.workflow_suite } else { $null }
    $cleanupStatus = if ($manifest -and $manifest.cleanup_result) { $manifest.cleanup_result.status } else { "not_recorded" }
    $results.Add([pscustomobject]@{
        application_id = $app
        started_at = $started.ToString("o")
        finished_at = $finished.ToString("o")
        duration_seconds = [math]::Round(($finished - $started).TotalSeconds, 1)
        process_exit_code = $exitCode
        run_status = if ($exitCode -eq 0) { "completed" } elseif ($exitCode -eq 3) { "L3_not_proven" } else { "needs_review" }
        session_id = if ($manifest) { $manifest.session_id } else { $null }
        application_version = if ($manifest) { $manifest.application_version } else { $null }
        capture_status = if ($manifest) { $manifest.capture_status } else { "no_manifest" }
        workflow_suite_status = if ($manifest) { $manifest.workflow_suite_status } else { "no_manifest" }
        analysis_maturity = if ($manifest) { $manifest.analysis_maturity } else { "L0" }
        conclusion_allowed = if ($manifest) { $manifest.conclusion_allowed } else { $false }
        steps_passed = if ($workflow) { $workflow.steps_passed } else { 0 }
        steps_failed = if ($workflow) { $workflow.steps_failed } else { 0 }
        installed_by_runner = if ($manifest) { $manifest.installed_by_runner } else { $null }
        installation_state_before = if ($manifest) { $manifest.installation_state_before } else { "not_recorded" }
        cleanup_status = $cleanupStatus
        session_manifest = $manifestPath
        report_root = $reportRoot
    })

    if ($exitCode -ne 0) {
        Write-Warning "$app returned $exitCode. Review workflow-results.md and the session manifest."
    }
}

$summaryPath = Join-Path $reportRoot "video-editor-batch-$stamp.csv"
$results | Export-Csv -Path $summaryPath -NoTypeInformation -Encoding utf8

Write-Host ""
Write-Host "Batch summary: $summaryPath"
Write-Host "No app was removed unless the same session installed it, closed it gracefully, and the ownership/policy checks passed."
Write-Host "L3 is only awarded when a version-pinned editing_workflow scenario verifies import, timeline edit, save/reopen and local export."

$failed = @($results | Where-Object { $_.process_exit_code -notin @(0, 3) })
$notL3 = @($results | Where-Object { -not $_.conclusion_allowed })
if ($failed.Count -gt 0) { exit 1 }
if ($StrictL3 -and $notL3.Count -gt 0) { exit 3 }
exit 0
