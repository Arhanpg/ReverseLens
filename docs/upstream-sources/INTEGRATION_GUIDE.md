# Upstream source integration guide

ReverseLens now pins seven official upstream repositories as shallow Git
submodules. This gives contributors version-accurate source for capability
research and adapter development while keeping upstream projects independently
licensed and independently maintainable.

## Initial source set

| Source | Why it is included | Primary ReverseLens integration surface |
|---|---|---|
| Blender | Full reference editor and a validated VSE scripting path | `bpy` automation, VSE strips, effects, keyframes and render assertions |
| OpenShot | Python editor with a structured project model | `.osp` parsing, timeline data, libopenshot and project round trips |
| Shotcut | Qt editor backed by MLT | MLT timeline, filters, transitions and export profiles |
| FFmpeg | Media processing foundation | Fixture generation, transforms, filters, encode and probe |
| MLT | Shared timeline/render engine | MLT project construction, filter graphs and rendering |
| OpenTimelineIO | Vendor-neutral timeline interchange | Canonical clip/track/time model and adapter experiments |
| VS Code | A version-matched example of a large Electron application | ASAR/source-map comparisons and workbench architecture study |

The installed application version is recorded independently from the source tag.
An `exact` match means the tag was selected to match the installed application in
the Phase 14 Windows baseline. `pinned_reference` means the repository is pinned
for integration research but was not asserted to match a local installation.

## How the sources should be used

1. Read the upstream architecture, build instructions, license and contribution
   guide before adapting code.
2. Identify a small, stable capability that ReverseLens needs (for example, a
   Blender VSE operation or an MLT project adapter).
3. Prefer a supported API, command-line interface, project format or library
   boundary over copying internal implementation code.
4. Implement a ReverseLens-owned adapter with explicit input/output schemas,
   version detection, bounded execution, diagnostics and provenance.
5. Test with generated synthetic projects and media, then reopen them in the
   corresponding version and validate the render with FFprobe.
6. Keep upstream modifications inside an upstream fork or submit them upstream;
   keep ReverseLens-specific adapters in this repository.

## Blender integration target

The first implementation target is the installed Blender 5.3.0 release pinned by
`third_party/upstream/sources.yaml`. ReverseLens includes:

- **Read-only inspector:** `desktop-runner/reverselens_desktop/blender_project.py` (`--disable-autoexec`, never saves target project).
- **Shared editor contract:** `desktop-runner/reverselens_desktop/editor_adapter.py`.
- **Full reference VSE adapter:** `desktop-runner/reverselens_desktop/blender_vse.py` — discovery, version/API-profile check, project creation, media import (video, audio, image, sequence, SRT-as-text), timeline editing (move/trim/split/reorder/transform/gap+overlap detection), modifiers (`BRIGHT_CONTRAST`, `COLOR_BALANCE`, etc.), transitions (`CROSS`, `GAMMA_CROSS`, `WIPE`), text strips, keyframes (`opacity`, `volume`, `position`, `scale`), fresh-process reopen verification, local MP4 render, and FFprobe validation via `media.probe_media()`.

See [BLENDER_VSE_INTEGRATION.md](BLENDER_VSE_INTEGRATION.md) for the complete CLI reference, feature matrix, and live integration test command.

```powershell
py -m reverselens_desktop blender-check
py -m reverselens_desktop blender-e2e --workspace "C:\Temp\rl-blender-e2e"
```

## Next adapters

After the Blender adapter is version-pinned and tested, use the same adapter
contract for MLT/Shotcut/Kdenlive and OpenShot. Keep each app's capability matrix
honest: unsupported features should be reported as unsupported or opaque rather
than emulated silently. Premiere Pro, DaVinci Resolve and After Effects should
use official scripting and interchange interfaces where available; do not
attempt to extract their proprietary source.
