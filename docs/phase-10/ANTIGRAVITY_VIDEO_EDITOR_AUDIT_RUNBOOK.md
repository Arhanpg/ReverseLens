# AntiGravity Runbook — ReverseLens Desktop Audit for Video Editors

**Date:** 2026-12-27  
**Applies to:** ReverseLens branch feat/desktop-deep-evidence-20261227  
**Host:** Windows 10/11, unlocked interactive desktop  
**Purpose:** Inspect installed desktop editors, produce traceable evidence bundles, and remove only packages that this audit explicitly installed.

> This is a runbook for AntiGravity or a human operator. It is not permission to install everything blindly, click through subscriptions, upload private media, or uninstall software that existed before the audit.

## 1. Important design constraints

1. ReverseLens is a Windows-hosted desktop runner. Do not run the UI Automation capture from WSL, a Linux container, a CI worker or a locked desktop session.
2. The catalog is a discovery/allowlist, not proof that every target is installed or has been tested. At the time of the saved baseline, only Blender, VS Code and Android Studio have output sessions.
3. WinApp CLI, pywinauto and PE analysis are evidence collectors. They do not reconstruct proprietary source code. Do not report a product as fully reverse-engineered because an engine returned exit code zero or generated a large text/JSON file.
4. The default WinApp pass is read-only: it does not click, type, drag, export, sign in, buy, upload or publish. An operator must perform the product workflow against a disposable local project.
5. Keep raw screenshots, recordings, frame folders, UI trees, process paths and PE inventories local. They can reveal project names, visible text, filenames or other private data. Review/redact before sharing.
6. Never run multiple desktop inspectors against the same foreground desktop at the same time.

## 2. Clone and prepare the Windows host

Open PowerShell (not WSL) and clone/check out the feature branch:

    git clone https://github.com/Arhanpg/ReverseLens.git
    Set-Location .\ReverseLens
    git fetch origin
    git checkout feat/desktop-deep-evidence-20261227

Install Python 3.10 or newer first, then install the runner and test dependencies:

    py --version
    py -m pip install --upgrade pip
    py -m pip install -e ".\desktop-runner[test]"

Check that WinApp CLI exists in the WinGet source before installing it:

    winget show --id Microsoft.winappcli --exact --source winget

Only if the exact result is the Microsoft WinApp CLI package and the publisher is expected:

    winget install --id Microsoft.winappcli --exact --source winget --accept-source-agreements --accept-package-agreements

Confirm the installed runner and catalog:

    py -m reverselens_desktop doctor
    py -m reverselens_desktop validate-registry
    py -m reverselens_desktop list --category video-editing
    .\scripts\desktop-app-lab.ps1 -List -Category video-editing

The runner uses pywinauto and pefile from its declared Python dependencies. The doctor output must be reviewed; do not assume every optional engine is available.

## 3. Installation preflight — record the starting state first

Before installation, record the output of:

    winget --version
    winget list

For each package to be tested, check its exact WinGet ID and publisher. Do not substitute a similarly named result, unofficial repack or random download URL. Re-check current versions on the test host; versions in the repository matrix are a dated snapshot, not a pin.

Previously catalogued WinGet-managed video targets:

| Application | Exact WinGet ID | Install policy |
|---|---|---|
| CapCut Desktop | ByteDance.CapCut | Exact ID + publisher verification required |
| Wondershare Filmora | Wondershare.Filmora | Exact ID + publisher verification required |
| OpenShot | OpenShot.OpenShot | Newly catalogued candidate; inspect exact current publisher/version before use |
| Shotcut | Meltytech.Shotcut | Exact ID + publisher verification required |
| Kdenlive | KDE.Kdenlive | Exact ID + publisher verification required |
| Blender | BlenderFoundation.Blender | Exact ID + publisher verification required |

Verify each package before deciding whether to install it:

    winget show --id ByteDance.CapCut --exact --source winget
    winget show --id Wondershare.Filmora --exact --source winget
    winget show --id OpenShot.OpenShot --exact --source winget
    winget show --id Meltytech.Shotcut --exact --source winget
    winget show --id KDE.Kdenlive --exact --source winget
    winget show --id BlenderFoundation.Blender --exact --source winget

The ReverseLens lifecycle repeats exact package/publisher verification immediately before a managed WinGet install. Do not bypass a publisher mismatch.

### Store/vendor-managed targets

- **Microsoft Clipchamp:** treat as an existing Windows/Store app. ReverseLens uses preinstalled_only and will not install or uninstall it. If it is not present and you decide to install it, confirm the Store listing and publisher manually. The Store product ID commonly used for Clipchamp is 9P1J8S7CCWWT; the optional Store install command is shown below, but accept it only after reviewing the Store package details:

      winget show --id 9P1J8S7CCWWT --exact --source msstore
      winget install --id 9P1J8S7CCWWT --exact --source msstore --accept-source-agreements --accept-package-agreements

- **Adobe Premiere Pro / After Effects:** install through the official Adobe Creative Cloud account and valid licence. Do not use third-party repacks or attempt unattended login/licence activation.
- **DaVinci Resolve:** use the official Blackmagic Design download/installer. Do not substitute a third-party WinGet RPC/helper package for Resolve.
- **Final Cut Pro / Apple Motion / Compressor:** macOS-only research targets, not Windows install targets.
- **Descript / Lightworks / VSDC:** vendor-managed products; use their official sites only after manual publisher/licence review.
- **LosslessCut:** the catalogue lists it only as a candidate. Some WinGet manifests use a portable ZIP package; do not add it to automatic uninstall until the runner supports explicit portable-folder cleanup.
- **Avidemux / HandBrake:** useful companion tools but are not full nonlinear editors. Verify the exact current WinGet package before adding them to a managed test batch.

## 4. Recommended test order

Start with the five standalone Windows NLEs where the catalog has package entries:

1. CapCut
2. Filmora
3. OpenShot
4. Shotcut
5. Kdenlive

Then inspect already-available specialist tools as useful: Blender Video Sequence Editor (VSE), OBS Studio, Audacity, VLC, Android Studio and VS Code. The latter two are not video editors; their old sessions are not video-editor test coverage.

Finally, test licensed/vendor-managed applications only when already available: Premiere Pro, DaVinci Resolve, After Effects and Clipchamp. These must use -PreinstalledOnly; ReverseLens must not attempt to manage their installation.

## 5. Batch install → inspect → auto-cleanup workflow

For the first broad pass, use the sequential PowerShell batch runner. It defaults to CapCut, Filmora, OpenShot, Shotcut and Kdenlive:

    .\scripts\desktop-video-editor-batch.ps1

Equivalent explicit command:

    .\scripts\desktop-video-editor-batch.ps1 -Applications @("capcut", "filmora", "openshot", "shotcut", "kdenlive") -DurationSeconds 60

The script:

1. saves a pre-test WinGet package-list snapshot under desktop-reports;
2. validates the ReverseLens catalog and profiles before installing anything;
3. processes one app at a time, never in parallel;
4. passes --install-if-missing for the WinGet-enabled targets by default;
5. waits for the operator's disposable-project setup prompt unless -NonInteractive is explicitly supplied;
6. runs the registered capture engines and relies on the per-session ownership guard for cleanup;
7. writes a batch CSV with each application's exit status.

The script does not force-delete anything. If an app was installed before the batch, ReverseLens records it as pre-existing and leaves it installed. If WinGet cannot find the exact package or the publisher does not match the catalog, stop and review rather than substituting another package.

For applications that must already be installed (Premiere Pro, DaVinci Resolve, After Effects, Clipchamp or Blender), run a separate preinstalled-only batch:

    .\scripts\desktop-video-editor-batch.ps1 -PreinstalledOnly -Applications @("premiere-pro", "davinci-resolve", "after-effects", "clipchamp", "blender")

For a multi-stage test where applications must remain installed after the first capture, use:

    .\scripts\desktop-video-editor-batch.ps1 -KeepApplicationInstalled

A package deliberately kept after its first session becomes pre-existing to later independent sessions. The batch script does not silently claim ownership across sessions. Use the manual installation journal and cleanup section below before removing a kept package.

Optional flags:
- -CaptureProcmon explicitly opts into a system-wide short Process Monitor trace. Leave it off for the standard desktop-editor batch.
- -NonInteractive skips the operator setup prompt and should be used only for a prepared, unattended baseline capture.
- -DurationSeconds is capped at 60 seconds by the WinApp recorder in this runner.

## 6. One-session install → inspect → auto-uninstall workflow

For a package that was confirmed absent before this test, and only when you are happy with a single capture session:

    .\scripts\desktop-app-lab.ps1 -App capcut -InstallIfMissing -DurationSeconds 60

Replace capcut with filmora, openshot, shotcut or kdenlive.

**Do not add -NonInteractive** for a manual workflow audit. The runner launches the app and waits for the operator to open a blank/disposable project and press Enter before the capture begins. Prepare the project before pressing Enter.

When the run ends, ReverseLens requests a graceful close. It only attempts WinGet uninstall if the app was absent before the session, the runner installed that exact package during that same session, uninstall policy permits it, -KeepApplicationInstalled was not set, the app closed successfully, and the recorded package ID matches the catalog. It never force-kills a process.

If the package was already present before the run, it will be left installed. This is intentional.

## 7. Multi-stage workflow inspection

A single passive capture cannot prove every editing feature. For a deep study, keep the test package installed across several manually prepared states:

- First run: create a disposable project and capture the home/workspace and media bin.
- Second: place the synthetic video/audio on tracks and capture the timeline, preview and inspector.
- Third: show trim/split/transition/effect/keyframe controls and capture that state.
- Fourth: show title/caption and audio controls.
- Fifth: show export settings, then verify an intentionally created local export and saved-project reopen.

For multiple states, use -KeepApplicationInstalled in the first managed run, or install the app manually after recording that it was absent. Then run each capture with the application open:

    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $root = Join-Path (Get-Location) "desktop-reports\manual-video-editor-stages"
    New-Item -ItemType Directory -Force -Path $root | Out-Null

    # Example: app already open and configured in the required stage.
    py -m reverselens_desktop inspect --app capcut --out (Join-Path $root "capcut-workspace-$stamp") --duration 25

Repeat with a new output folder for each prepared state. The inspect subcommand attaches to a running app; it does not install or uninstall applications. When all stage captures are complete, close the application normally.

**Important ownership distinction:** once a managed install has been deliberately kept after its first run (or installed separately), a later independent ReverseLens session treats it as pre-existing. It will not auto-uninstall it. This prevents a later session from deleting an app without owning its installation. If a multi-stage test began with an absent package and the package was installed solely for this test, use the exact package ID recorded in your own installation journal for the final removal step below.

## 8. Manual cleanup for a multi-stage batch

Keep an explicit journal with one row per package:

| Package ID | Was installed before test? | Installed by this test? | All stages complete? | User approved removal? |
|---|---:|---:|---:|---:|
| ByteDance.CapCut | false/true | false/true | false/true | false/true |
| Wondershare.Filmora | false/true | false/true | false/true | false/true |
| OpenShot.OpenShot | false/true | false/true | false/true | false/true |

Before removing anything, confirm the application is closed and the journal proves that it was absent before the test and installed solely for the test. Then review the exact package and uninstall interactively:

    winget list --id ByteDance.CapCut --exact
    winget uninstall --id ByteDance.CapCut --exact --interactive

Substitute only the exact package ID recorded in your journal. Never use a broad wildcard uninstall command. Never remove Clipchamp, Adobe, Blackmagic, Unity, Unreal, or any app that existed before this audit. If ownership or initial state is uncertain, keep the application and ask the owner before removal.

## 9. Disposable test fixture

Use only synthetic content made specifically for this test:

- a 10–15 second 1920×1080, 30 fps video test card with a moving shape and visible frame counter;
- a short synthetic WAV tone/silence track;
- one PNG colour/test card;
- one short SRT caption fixture.

Create a scratch folder such as $env:TEMP\ReverseLensVideoTests. Record hashes for every fixture. Do not use personal videos, client work, private repositories, personal voice recordings, licensed stock assets or copyrighted music.

Use a project name such as ReverseLens_Test_capcut_20261227. Set 1920×1080/30 fps only if the app supports it and record the actual project settings.

## 10. Required operator workflow for each editor

At minimum, record whether the feature is supported, the UI label/shortcut as displayed, and the evidence file for each step:

1. Launch/home screen; create a new blank project.
2. Project settings: resolution, frame rate, pixel aspect and colour settings.
3. Import: video, audio, image and subtitle fixture.
4. Media bin/project browser: source properties, folders, thumbnails and relinking behavior.
5. Timeline: track types, clip placement, zoom, snapping, playhead and track visibility.
6. Basic editing: select, trim, split, move, ripple/roll where supported, undo and redo.
7. Effects: transition, effect stack, numeric parameter adjustment and keyframes where supported.
8. Transform: crop, scale, rotation, position and aspect-ratio handling.
9. Audio: gain, mute, fade, waveform and mixer controls.
10. Titles/captions: text editing, SRT import, timing and export options.
11. Export: container, codec, resolution, fps, bitrate/quality and audio settings. Do not upload or publish.
12. Persistence: save, close, reopen and compare project state.
13. Quality check: inspect the local output using ffprobe if available; record duration, dimensions, frame rate, video codec, audio codec and stream count.

Do not mark a feature as failed merely because it is not present in a particular application. Use unsupported_by_product, not_observed, blocked or not_run as appropriate.

## 11. Review criteria and final artifacts

For each app/session, review:

- manifest.json: host, app identity/version, process inventory, selected engines, per-command results, coverage assessment, quality gaps and artifact hashes.
- reports/coverage-assessment.md: whether the session reached observation or semantic mapping, and which gaps remain.
- reports/accessibility-analysis.md: tree and interactive-element counts/search coverage.
- reports/binary-analysis.md: loaded module/hash/dependency metadata and limitations.
- winapp-cli/recording.mp4.frames/manifest.json: timestamped frame evidence.
- reports/test-results.md: engine statuses, warnings, errors and artifact count.

Only publish sanitized summaries. Keep raw local artifacts out of Git unless individually reviewed and explicitly approved for publication.

## 12. AntiGravity instruction block

Use the following as the execution prompt after checking out the feature branch:

> Act as the Windows desktop audit operator for ReverseLens. First read desktop-runner/README.md, docs/phase-10/APPLICATION_TEST_MATRIX.md, docs/phase-10/ANTIGRAVITY_VIDEO_EDITOR_AUDIT_RUNBOOK.md and the video-editing profile in desktop-runner/config/test_profiles.yaml.
>
> Run only on the unlocked Windows host. Do not use WSL. Run doctor, validate-registry and list the video-editing targets. Record the pre-existing installed-app/package list before changes. Inspect each exact WinGet package with winget show --id ID --exact --source winget; do not install on publisher mismatch or uncertain identity.
>
> Execute one app at a time, starting with CapCut, Filmora, OpenShot, Shotcut and Kdenlive. Use the synthetic fixture and operator workflow above. Avoid logins, subscriptions, cloud upload, stock downloads, online collaboration and publishing. Use -InstallIfMissing only for packages proven absent and only for a single-session auto-cleanup test. Use -KeepApplicationInstalled only when multiple stages are planned; retain an ownership journal and do not let a later session claim ownership of that install.
>
> Do not automate clicks, drags, keyboard input or export in this read-only capture pass. Ask the operator to prepare the required app state, then run a capture and store it in a unique output folder. Repeat for each state. Do not run two captures concurrently.
>
> For every app, produce a per-feature result table with supported, not_observed, unsupported_by_product, blocked, not_run or failed; attach frame timestamps and exact artifact paths. Separate direct observation from inference. Never claim source-code recovery from UIA/PE metadata. Mark the test as passed only after its evidence and acceptance checks are reviewed.
>
> At the end, remove only apps that the journal proves were installed solely for this test and that are closed. Use exact package IDs only. If there is uncertainty, keep the package and report it. Never delete pre-existing apps. Do not commit raw evidence or secrets to Git. Finish by producing a concise audit summary and a list of remaining gaps; do not modify testing_status to passed without actual local evidence.
