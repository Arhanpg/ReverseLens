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
`third_party/upstream/sources.yaml`. ReverseLens now includes a read-only inspector
in `desktop-runner/reverselens_desktop/blender_project.py`. It opens a supplied
`.blend` file in a separate Blender process with automatic script execution
disabled and returns a path-minimised JSON inventory of scenes, sequencer strips,
frame ranges and render settings. It never saves the target project. Run it with:

```powershell
py -m reverselens_desktop.blender_project "C:\\path\\to\\project.blend"
```

The existing Phase 14 headless VSE proof remains a separate workflow acceptance
baseline, not evidence that a general-purpose editor automation adapter is
already complete. Extend the version-aware integration around Blender's Python
API and keep the following editing operations separately testable:

- create a disposable `.blend` project and scene;
- import synthetic video, audio and image strips;
- inspect track/channel, frame range and strip types;
- split/trim clips and set supported transforms/effect properties;
- add a text strip and configure title properties;
- save and reopen in a fresh Blender process;
- render to a local output path and validate streams, duration, resolution and
  frame rate with FFprobe.

Do not copy Blender source files into ReverseLens' own package. The submodule is
for study/build/reference; runtime integration should use a compatible installed
Blender executable and its documented Python API unless a separately reviewed
library integration is justified.

## Next adapters

After the Blender adapter is version-pinned and tested, use the same adapter
contract for MLT/Shotcut/Kdenlive and OpenShot. Keep each app's capability matrix
honest: unsupported features should be reported as unsupported or opaque rather
than emulated silently. Premiere Pro, DaVinci Resolve and After Effects should
use official scripting and interchange interfaces where available; do not
attempt to extract their proprietary source.
