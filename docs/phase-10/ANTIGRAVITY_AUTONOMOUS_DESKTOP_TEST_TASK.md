# AntiGravity Autonomous Desktop Reverse-Engineering Task

**Purpose:** run the Windows desktop audit end-to-end without asking the user to manually operate every editor dialog.  
**Branch:** feat/autonomous-desktop-testing-20261227  
**Host:** unlocked, interactive Windows desktop  
**Primary automation:** Appium WinCore

## Non-negotiable rules

1. Never use output file count, line count, DLL count or UIA node count as a quality score.
2. Never claim an editing feature works because its button appears in a UI tree. Execute the feature and verify its post-condition.
3. Never invent AutomationIds, XPath selectors, menu labels, keyboard shortcuts, process names or project-file paths. Use actual evidence from the current application/version.
4. Use only disposable projects and ReverseLens-generated synthetic media. Never open an existing personal/client project.
5. Never bypass licences, sign-in, subscriptions, MFA, activation, payment, cloud upload, stock-library purchase, publishing or terms dialogs. Mark the affected test blocked and move to the next app.
6. Never upload footage/screenshots/UI trees/logs to a cloud model or third-party endpoint. Keep raw artifacts on the local host unless the user explicitly approves a reviewed/redacted export.
7. Never force-kill the target application. Never uninstall an app that was already installed before the current ReverseLens session.
8. If UIA/WinCore cannot see a custom-drawn/GPU canvas, do not guess coordinates or click OCR output. Try a documented accessible surface/WebView2 context; otherwise report the UI region as opaque.
9. Do not create a fabricated app scenario from a feature checklist. The scenario must be based on the real observed UI and exact app version.
10. Run one application at a time. Do not run multiple desktop automation sessions concurrently.

## Phase 0 — Verify environment and ownership

Run PowerShell in the repository root (not WSL):

~~~powershell
git status --short
git branch --show-current
py --version
node --version
appium --version
appium driver list --installed
py -m reverselens_desktop doctor
py -m reverselens_desktop engines
py -m reverselens_desktop validate-registry
winget list
~~~

If the branch is not feat/autonomous-desktop-testing-20261227, stop and report the checked-out branch. If validation fails, fix the environment/repository first. Do not install a replacement or similarly named package without exact-ID and publisher verification.

Verify FFmpeg and FFprobe are both available before video editing workflow tests:

~~~powershell
ffmpeg -version
ffprobe -version
~~~

If either is absent, run the documented setup option only after reviewing the Gyan.FFmpeg publisher and GPL-3.0 licensing note:

~~~powershell
.\scripts\setup-desktop-automation.ps1 -InstallMediaTools
~~~

If Appium/WinCore is not installed, use the checked setup script:

~~~powershell
.\scripts\setup-desktop-automation.ps1 -InstallWinAppCli -InstallTesseract -InstallIlSpy -InstallMediaTools
~~~

Do not download Ghidra automatically. Only use it when GHIDRA_HOME points to an existing reviewed installation and the user has asked for deep native analysis.

## Phase 1 — Run one discovery pass for each app

Default managed Windows editor set:

- capcut
- filmora
- openshot
- shotcut
- kdenlive

Run them sequentially:

~~~powershell
py scripts/run_desktop_deep_analysis.py --apps capcut filmora openshot shotcut kdenlive
~~~

The orchestrator uses the no-prompt auto-test path. It records the initial WinGet inventory, installs only a missing exact package after the ReverseLens publisher checks, launches each app, attaches WinCore, captures passive observations, generates synthetic fixtures and looks for a matching scenario YAML.

For licensed/vendor-managed apps, test only existing installations:

~~~powershell
py scripts/run_desktop_deep_analysis.py --apps premiere-pro davinci-resolve after-effects clipchamp blender --preinstalled-only
~~~

Do not automatically install or uninstall Adobe, Blackmagic, Store-managed Clipchamp, Unity or Unreal.

## Phase 2 — Author a real app/version scenario from evidence

For every app that has no scenario, inspect the newly created session directory:

    desktop-reports/<application-id>/<session-id>/

Read and inspect at least:

- application.json and manifest.json: exact app identity, version, process aliases, install ownership.
- appium-wincore/page-source.xml: real UIA/MSAA hierarchy and AutomationIds.
- appium-wincore/appium-screenshot.png: actual current workspace.
- appium-wincore/control-summary.json: control types and actionable count.
- appium-wincore/windows.json: target HWND and process/window identity.
- automation/scenario-authoring-brief.md: app-specific goals from the video-editing profile.
- test-workspace/fixture-manifest.json: synthetic test asset paths, hashes and media metadata.
- reports/coverage-assessment.md and reports/accessibility-analysis.md: observed coverage and opaque regions.

Then create:

    desktop-runner/config/generated_scenarios/<application-id>.yaml

Use the actual observed AutomationId/control hierarchy. Pin it to the precise application version in the manifest. The scenario must define:
- stable unique scenario_id;
- exact application_id and application_version;
- workflow_class: editing_workflow;
- feature IDs plus feature_matrix entries;
- every feature's exact evidence_step_ids;
- the workflow_evidence step map for all five L3 gates;
- the complete mutation safety block;
- step-by-step capture/assert/action operations derived from visible controls.

### Required safety block

~~~yaml
safety:
  disposable_workspace: true
  synthetic_media_only: true
  source_media_immutable: true
  no_network_uploads: true
  no_publishing: true
  allow_ui_mutation: true
~~~

### Required L3 evidence categories

1. project_created: a create-project UI action and a project-file assertion.
2. synthetic_media_imported: an import action and an observable media-bin/count assertion.
3. timeline_operation_verified: before capture, one real trim/split/move/transition/effect/keyframe operation, after capture, and a screenshot-difference assertion.
4. save_reopen_verified: a save operation, file existence assertion, reopen operation and visible restored workspace/project state.
5. export_verified: an export action, output path confirmation and successful FFprobe media assertion.

A standalone boolean set to true does not count. The scenario validator requires actual step IDs with the prescribed action and assertion types.

## Phase 3 — Execute the authored scenario without manual user operation

Run the app's scenario:

~~~powershell
py -m reverselens_desktop auto-test --app <application-id> --scenario desktop-runner/config/generated_scenarios/<application-id>.yaml --strict-l3
~~~

This command has no Enter prompt. ReverseLens installs/launches within its ownership policy, attaches WinCore, generates fresh synthetic fixtures in a disposable workspace, executes the scenario, captures per-step screenshots/XML/JSON, saves workflow results, closes the automation session without closing the target app unexpectedly, then applies same-session cleanup rules.

If a scenario action fails:
1. Read automation/scenario-results.json and the matching step's screenshot/XML.
2. Inspect the actual current UI state and app version.
3. Repair only the selector/action that the evidence proves is wrong.
4. Rerun that app scenario from a clean disposable project.
5. Do not increase retries by switching to guessed coordinate clicking or OCR-only selection.

Allow up to three evidence-led repair attempts for an app. After that, mark the failing workflow/feature blocked, not_observed or failed with an explicit reason and move on. Do not get stuck indefinitely on one vendor app.

If a UI is intentionally inaccessible (custom canvas, GPU surface, modal dialog), report the limitation and try only a documented safe automation route. Do not circumvent a subscription or licence screen.

## Phase 4 — Deep static-analysis tools

Run the normal bounded set first (pefile + LIEF + managed .NET checks). Only if a real product question needs native pseudocode and a reviewed Ghidra installation is available:

~~~powershell
py scripts/run_desktop_deep_analysis.py --apps <application-id> --preinstalled-only --ghidra
~~~

Ghidra is opt-in and limited to the primary executable with capped function/pseudocode output. Do not decompile every loaded DLL. ILSpy is used only for valid managed assemblies. The output must clearly say that reconstructed pseudocode/decompiled C# is not the original source tree.

## Phase 5 — Review outputs

For each app, review:

- manifest.json: engine statuses, host/app version, install ownership, hashes, coverage and workflow status.
- reports/workflow-results.md: exact scenario and L3 readiness.
- automation/scenario-results.json: per-step status, action, expected/actual results, timings and evidence files.
- reports/coverage-assessment.md: visual, semantic UIA, binary and workflow coverage.
- reports/binary-analysis.md: loaded binary metadata and decompiler limits.
- test-workspace/fixture-manifest.json: generated fixture hashes.
- local exported media and the FFprobe results.

Run the aggregate summary:

~~~powershell
py scripts/desktop_static_analysis.py --output-root desktop-reports
~~~

It writes deep-batch-readiness.json and deep-batch-readiness.md.

Only a session with analysis_maturity=L3 and conclusion_allowed=true can be called workflow-verified. L0/L1/L2 remain partial. A session that did not have an app-specific scenario should be reported as scenario-not-run, not as a completed audit.

## Phase 6 — Final response to the user

Provide one table per application showing:
- exact app version and host;
- capture status;
- workflow suite status;
- L0/L1/L2/L3 maturity;
- supported/unsupported/not-observed/blocked/failed features;
- evidence-linked failed steps and app-specific limitations;
- save/reopen status;
- FFprobe export status;
- install ownership and cleanup outcome.

Be explicit about apps that were not installed, required a paid licence, did not expose UIA, could not be launched, or had a failed export. Do not claim the entire product is reverse-engineered from one workflow. Never use output line count as a quality metric.

## Batch completion rule

The run is complete when every requested application has one of:
- L3 for the named workflows;
- blocked with an exact environment/licensing/accessibility reason;
- failed with reproducible evidence;
- not_run with a stated reason.

Do not keep retrying a blocked app forever. Do not change registry testing_status to passed until a reviewer can open and validate the evidence bundle.
