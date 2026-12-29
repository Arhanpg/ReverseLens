# Third-party upstream source references

ReverseLens uses Git submodules to pin selected official upstream repositories. The parent repository stores only the submodule commit pointers and this registry; it does not absorb or relicense the upstream source trees.

| Project | Pinned release | License recorded for the upstream release | ReverseLens focus |
|---|---|---|---|
| [Blender](https://github.com/blender/blender) | `v5.3.0` | GPL-3.0-or-later | Video Sequence Editor, `bpy`, project model, render pipeline |
| [OpenShot](https://github.com/OpenShot/openshot-qt) | `v4.3.0` | GPL-3.0-or-later | Python UI, timeline and project model |
| [Shotcut](https://github.com/mltframework/shotcut) | `v26.11.15` | GPL-3.0-or-later | Timeline, filters, transitions and MLT integration |
| [Visual Studio Code](https://github.com/microsoft/vscode) | `1.151.1` | MIT | Workbench, editor, extension host and webview |
| [FFmpeg](https://github.com/FFmpeg/FFmpeg) | `n8.1.2` | LGPL-2.1-or-later; GPL-2.0-or-later when GPL components are enabled | Media demux/mux, filters, codecs and transcoding |
| [MLT Framework](https://github.com/mltframework/mlt) | `v7.42.0` | LGPL-2.1-or-later | Timeline engine, filters, transitions and rendering |
| [OpenTimelineIO](https://github.com/AcademySoftwareFoundation/OpenTimelineIO) | `v0.18.1` | Apache-2.0 | Timeline schema, interchange and adapters |

Exact commit IDs, submodule paths, installed-version matches, and intended study areas are maintained in [`third_party/upstream/sources.yaml`](third_party/upstream/sources.yaml). The tags are pinned as Git submodule commits so checkout does not depend on a moving branch or a future retag.

## License and redistribution notice

The license labels above are an inventory aid, not legal advice or a substitute for each project's full license text. Always read the license files and notices inside the checked-out submodule at the pinned commit. FFmpeg's effective license depends on build configuration and enabled components. Some projects also have third-party dependencies with separate terms. Submodule integration alone does not grant permission to redistribute binaries, assets, trademarks, or modified source outside the upstream license conditions.

ReverseLens remains licensed under Apache-2.0. The upstream submodules are independently licensed and are **not** relicensed by that parent-project license.
