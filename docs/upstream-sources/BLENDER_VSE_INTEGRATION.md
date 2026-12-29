# Blender VSE Integration (Phase 16 Reference Editor Adapter)

ReverseLens provides a reusable, version-aware Blender Video Sequence Editor (VSE) adapter in `desktop-runner/reverselens_desktop/blender_vse.py`, implementing the shared `VideoEditorAdapter` contract in `desktop-runner/reverselens_desktop/editor_adapter.py`.

## Design Principles

- **Official API only:** Executes an installed Blender binary via `--background --factory-startup` (for new disposable projects) or `--disable-autoexec` (for reopen/inspect). No Blender source files are copied or relicensed; upstream `third_party/upstream/blender` (`v5.3.0`, `02f0899d78e374b63e7181d9061e1f7ab03419cc`) is strictly a reference.
- **Reuses existing ReverseLens modules:** Delegates read-only inspection to `blender_project.inspect_blend_project()`, synthetic fixture generation to `media.generate_synthetic_fixtures()`, and export verification to `media.probe_media()`.
- **No silent overwrites or symlink escapes:** Rejects symlink `.blend` inputs and refuses to overwrite an existing `.blend` unless `overwrite=True` / `--overwrite`.
- **No silent stdin hangs:** Always passes `stdin=subprocess.DEVNULL` and explicit timeouts.
- **Honest capability reporting:** Unsupported operations return explicit `status: "unsupported"` entries rather than faking results.

## Feature Matrix

| Capability | Status | Notes |
|---|---|---|
| Discovery & version check | Implemented & unit-tested | Explicit path → `REVERSELENS_BLENDER_EXECUTABLE` → `PATH` → Windows `Program Files` |
| API profile detection | Implemented & unit-tested | `blender_5_plus` (`media_type='VIDEO'`, `strips`), `blender_4_4_strips`, `blender_legacy_sequences` |
| Project creation | Implemented & tested | Resolution, fps, frame range, sample rate, channels, overwrite guard |
| Video / audio / image / sequence import | Implemented & tested | Tracks each imported strip & duration |
| SRT subtitle import | Implemented as `TEXT` strips | Native SRT track import explicitly marked `unsupported` |
| Timeline editing | Implemented & tested | Move, trim, split, duration, reorder (channel), transform, gap & overlap detection |
| Effects & transitions | Implemented & tested | `opacity`, `BRIGHT_CONTRAST`, `COLOR_BALANCE`, `CROSS`, `GAMMA_CROSS`, `WIPE`, audio `volume`; others return `unsupported` |
| Text / title strips | Implemented & tested | Text, font size, location, blend type, duration |
| Keyframes & animation | Implemented & tested | `opacity`, `volume`, `position`, `scale` (checked across legacy `fcurves` and Blender 5.x layered `channelbags`) |
| Fresh-process save & reopen verification | Implemented & tested | Reopens via `--disable-autoexec`, verifies scene/strip count, types, channels, frame ranges, text, modifiers, keyframes |
| Local MP4 render + FFprobe validation | Implemented & tested | H.264/AAC MP4 validated with `media.probe_media()` |
| Native SRT track / proprietary project import / cloud sync | Unsupported (explicit) | Reported in `capabilities.unsupported_features` |

## CLI Usage

```powershell
# Check installed Blender version, API profile, and capabilities
py -m reverselens_desktop blender-check

# Read-only inspect any local .blend (--disable-autoexec)
py -m reverselens_desktop blender-inspect --project "C:\path\to\disposable.blend"

# Create a blank disposable VSE project
py -m reverselens_desktop blender-create --project "C:\Temp\demo.blend" --width 1280 --height 720 --fps 30 --frame-end 120

# Execute a JSON edit plan + verify fresh reopen + optional render & FFprobe
py -m reverselens_desktop blender-run --project "C:\Temp\demo.blend" --plan "C:\Temp\plan.json" --render "C:\Temp\out.mp4" --overwrite

# Render an existing disposable .blend and validate via FFprobe
py -m reverselens_desktop blender-render --project "C:\Temp\demo.blend" --output "C:\Temp\out.mp4" --width 1280 --height 720 --fps 30 --duration 4.0

# Run full synthetic end-to-end verification (fixtures -> edit -> save/reopen -> render -> FFprobe)
py -m reverselens_desktop blender-e2e --workspace "C:\Temp\rl-blender-e2e" --out-json "C:\Temp\rl-blender-e2e\result.json"
```

## Running the Real Blender Integration Test

```powershell
$env:REVERSELENS_BLENDER_EXECUTABLE = "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
py -m pytest desktop-runner/tests/test_blender_vse.py -v
```

When `REVERSELENS_BLENDER_EXECUTABLE` is not set (such as on Linux GitHub CI), the live integration test skips cleanly while all deterministic unit/mocked tests still run.

## Shared Contract for Future Editors

`editor_adapter.py` defines `EditorCapabilities`, `ProjectSpec`, `MediaExpectation`, `ValidationResult`, and `VideoEditorAdapter` so future adapters for **Shotcut**, **Kdenlive**, **OpenShot**, **MLT**, and **OpenTimelineIO** share one uniform contract.
