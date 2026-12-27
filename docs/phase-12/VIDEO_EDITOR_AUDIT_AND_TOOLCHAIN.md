# Video Editor Agent — Application Audit & Toolchain Study

**Date:** 2026-12-27  
**Scope:** Priority study for the Video Editor Agent (10 Primary NLEs/motion tools, 3 Related audio/media/recording apps, 4 Asset Creation tools), separating **direct local ReverseLens observations** from **documented/inferred capabilities**.

> **Evidence boundary:** Passive Windows UI captures (L1/L2) and static source/package inventories do **not** verify editing semantics, export codecs, or proprietary project internals. Only features verified via L3 operator workflows or official vendor documentation/open-source code are stated as verified.

---

## Part 1 — 17-Application Audit Matrix (Phase 6)

### Priority Tier 1: Primary (10)

| # | App | Local Status (`2026-12-27`) | Timeline / Project Format | Key Direct Observations (Win11 26300) | Automation / Scripting Interface | Interchange & Export |
|---:|---|---|---|---|---|---|
| 1 | **CapCut Desktop** | Installed (launcher exited mid-run on 1st pass) | Proprietary JSON draft folders (`draft_content.json` — *documented/inferred, not yet inspected locally*) | `CapCut.exe` launched & exited (`1→0`); retry needs manual first-run completion | UI automation (`winapp-cli` / WinCore / `pywinauto`); no official public desktop scripting API | MP4/MOV/SRT (vendor UI); cloud sync excluded from audit |
| 2 | **Wondershare Filmora** | Installed (`partial` L1/L2) | Proprietary `.wfp` project container (*documented/inferred*) | 2 procs, **80 PE modules**, 149 timestamped frames; Qt/custom UI exposed **0 actionable UIA controls** | Visual/OCR + WinCore/WinApp fallback; no official public desktop scripting API | MP4/MKV/MOV/AVI/WMV/GIF/SRT (*documented*) |
| 3 | **Adobe Premiere Pro** | Not installed (`preinstalled_only`) | Proprietary `.prproj` (gzipped XML — *documented*) | Not locally observed | **UXP API** (modern plugins) + legacy **ExtendScript (JSX)** | **FCPXML, AAF, EDL, OMF, SRT/WebVTT**; Media Encoder presets (*documented*) |
| 4 | **DaVinci Resolve** | Not installed (`preinstalled_only`) | SQLite/PostgreSQL project DB + `.drp` archive (*documented*) | Not locally observed | **Python / Lua Scripting API** (`DaVinciResolveScript`) | **OTIO (built-in), FCPXML, AAF, EDL, XML, SRT**; H.264/H.265/ProRes/DNxHR (*documented*) |
| 5 | **Blender VSE** | Installed (`succeeded` L1/L2) | Open `.blend` binary format | 2 procs, 21 PE modules, 7 tree / 4 meaningful UIA controls (GPU viewport) | **First-class Python API (`bpy.ops.sequencer`, `bpy.types.SequenceEditor`)** | FFmpeg muxer (MP4/MKV/WebM/MOV/H.264/HEVC/AV1), EXR/PNG sequences; OTIO via add-on |
| 6 | **Shotcut** | Installed (`succeeded` L1/L2) | Open **MLT XML** (`.mlt`) | **244 UIA nodes / 242 interactive / 112 typed matches**, 133 meaningful `pywinauto` controls, **73 PE modules** | Direct `.mlt` XML generation + `melt` CLI rendering + Qt UIA | FFmpeg/libavformat (H.264/HEVC/ProRes/DNxHR/VP9/AV1), **EDL export**, SRT/WebVTT |
| 7 | **Kdenlive** | `install_failed` (`0x80072f0d` TLS CA error) | Open **MLT XML** (`.kdenlive`) | Blocked on `download.kde.org` CA validation (never bypassed) | Direct `.kdenlive` (MLT XML) + `melt` CLI + **OTIO import/export** | FFmpeg presets, **OTIO**, SRT/ASS subtitles |
| 8 | **OpenShot** | Installed (`succeeded` L1/L2) | Open JSON project (`.osp`) | **185 UIA nodes / 184 interactive / 48 typed matches**, 126 meaningful `pywinauto` controls, **27 PE modules** | Direct `.osp` JSON generation + `libopenshot` C++/Python bindings | FFmpeg export presets, **EDL/XML** (via OpenShot), SRT/VTT |
| 9 | **Microsoft Clipchamp** | Installed (`succeeded` L1/L2) | Web/cloud-backed project state (WebView2) | 7 procs (`Clipchamp.exe` + 6 `msedgewebview2.exe`), 27 tree / 74 meaningful `pywinauto` controls, **35 PE modules** | WebView2 UIA / optional CDP (only if explicitly exposed) | MP4 (H.264), GIF, SRT captions (*documented*) |
| 10 | **Adobe After Effects** | Not installed (`preinstalled_only`) | Proprietary `.aep` / `.aepx` (XML — *documented*) | Not locally observed | **ExtendScript (`aerender.exe` CLI)** + emerging UXP | ProRes/H.264/EXR/PNG/JSON (Lottie via plugins); Dynamic Link to Premiere (*documented*) |

### Priority Tier 2: Related Production Apps (3)

| # | App | Local Status | Role | Key Capabilities & Scripting (*documented*) |
|---:|---|---|---|---|
| 11 | **OBS Studio** | Not installed | Screen recording & capture | Scene JSON collections, **Python/Lua scripting + `obs-websocket` v5**, MKV/MP4/FLV remuxing, NVENC/AMF/x264, RNNoise/VST audio filters |
| 12 | **Audacity** | Not installed | Audio editing & noise reduction | `.aup3` (SQLite), **`mod-script-pipe` named-pipe API**, spectral/noise reduction, loudness normalization, WAV/FLAC/MP3/OGG via FFmpeg |
| 13 | **VLC Media Player** | Not installed | Playback & verification | `libVLC`, Lua extensions, HTTP/RC control, SRT/ASS/SSA subtitle testing, broad codec/container playback oracle |

### Priority Tier 3: Asset Creation Apps (4)

| # | App | Local Status | Role | Key Capabilities & Scripting (*documented*) |
|---:|---|---|---|---|
| 14 | **Adobe Photoshop** | Not installed (`preinstalled_only`) | Raster graphics / thumbnails | PSD/PSB layers, masks, adjustments, **UXP + ExtendScript**, Action playback |
| 15 | **GIMP** | Not installed | Open-source raster editor | XCF format, **Python-Fu / Script-Fu batch mode**, layer masks, color curves, PNG/WebP/TIFF/PSD export |
| 16 | **Krita** | Not installed | Digital art / animation | `.kra` (ZIP+XML), **Python scripting API**, keyframe raster animation, FFmpeg render integration |
| 17 | **Inkscape** | Not installed | Vector graphics / titles / overlays | Native **SVG** (programmatically editable!), CLI export (`inkscape --export-type=png/pdf`), Python extensions |

### Cross-Cutting Functional Audit Checklist (22 Areas)
Every interactive L3 audit scenario must verify (with before/after screenshots + `ffprobe` export checks):
1. Media import & supported formats
2. Project & timeline structure
3. Tracks & layers
4. Clip placement, trimming, splitting & ripple editing
5. Transitions
6. Effects & filters
7. Keyframes & animation
8. Text, titles & captions
9. Subtitle workflows (SRT/ASS/VTT)
10. Audio mixing & fades
11. Noise reduction
12. Colour correction & grading
13. Masks, compositing & chroma key
14. Proxy files & caching
15. Preview / render pipelines
16. Export presets
17. Supported codecs & containers
18. Resolution, frame rate, bitrate & quality settings
19. Saving & reopening projects
20. Project-file format & documented interchange support
21. Keyboard shortcuts
22. Scripting APIs & automation possibilities

---

## Part 2 — Video Editor Agent Toolchain Evaluation (Phase 7)

### Media & Transcoding
| Tool | License | Role | Maintenance | Recommendation |
|---|---|---|---|---|
| **FFmpeg** | LGPL-2.1+ / GPL-2+ (build-dependent; `Gyan.FFmpeg` is GPL-3.0) | Trim, concat, filtergraph, transcode, mux, audio filters, burn-in subtitles | Very active | **Primary execution engine** (core media backend) |
| **FFprobe** | Same as FFmpeg | Container, stream, codec, fps, bitrate, duration validation | Very active | **Mandatory L3 export oracle** |
| **MediaInfo** | BSD-2-Clause | Human/JSON container & codec metadata verification | Active | Optional secondary validation alongside FFprobe |
| **ExifTool** | Perl Artistic / GPL | Camera/color/timecode/orientation metadata inspection | Active | Optional ingest metadata inspector |
| **GStreamer** | LGPL-2.1+ | Pipeline-based streaming/realtime graph engine | Active | Defer unless live capture/streaming graph needed beyond FFmpeg |

### Timeline & Edit Interchange
| Format / Tool | License | Role | Recommendation |
|---|---|---|---|
| **OpenTimelineIO (OTIO)** | Apache-2.0 | Vendor-neutral timeline IR (tracks, clips, transitions, markers, metadata) | **Primary canonical timeline IR** for Video Editor Agent |
| **EDL (CMX 3600)** | Open convention | Simple single-track cut/transition interchange | Secondary export adapter for legacy NLEs |
| **XML (FCPXML / MLT XML)** | Open / vendor spec | Shotcut/Kdenlive (`.mlt`) & Premiere/Resolve (`FCPXML`) interchange | **High priority adapter** for MLT-based & Resolve handoff |
| **SRT / ASS** | Open specs | Plain timed captions (SRT) & styled karaoke/positioning (ASS) | **Core subtitle layer** (generate SRT + ASS, render via FFmpeg `libass`) |

### Video Analysis & Assets
| Tool | License | Role | Recommendation |
|---|---|---|---|
| **OpenCV** | Apache-2.0 | Frame sampling, histograms, blur/motion detection, masks | **Adopt** for visual QC & smart-cut signals |
| **PySceneDetect** | BSD-3-Clause | Automated shot/scene boundary detection (outputs EDL/CSV/timestamps) | **Adopt** for automatic rough-cut segmentation |
| **ImageMagick** | Apache-2.0 | Still resizing, thumbnails, title cards, sprite/frame contact sheets | Optional (Pillow covers most simple Python ops cleanly) |

### Audio Processing
| Tool | License | Role | Recommendation |
|---|---|---|---|
| **FFmpeg audio filters** | Same as FFmpeg | `loudnorm` (EBU R128), `acompressor`, `afade`, `highpass`/`lowpass`, `anlmdn` | **Primary audio filter layer** (zero extra binary deps) |
| **SoundFile** | BSD-3-Clause | Fast WAV/FLAC/OGG array I/O | **Adopt** if doing Python DSP |
| **librosa** | ISC | Beat/onset/tempo/spectral analysis for music-synced edits | Optional feature extra (heavier SciPy/Numba deps) |
| **RNNoise** | BSD-3-Clause | Real-time neural speech denoising (`arnndn` filter in FFmpeg!) | **Adopt via FFmpeg `arnndn`** (no separate process needed) |
| **Audacity `mod-script-pipe`** | GPL-2.0+ | External batch macro execution inside Audacity | Optional adapter only when user explicitly runs Audacity |

### AI, Speech & Text
| Tool | License | Role | Recommendation |
|---|---|---|---|
| **faster-whisper** | MIT | Local CTranslate2 Whisper transcription + word timestamps | **Primary ASR / caption engine** (optional GPU/CPU extra) |
| **Tesseract OCR** | Apache-2.0 | Screenshot text/coordinate hints for opaque desktop UIs | **Adopt as optional UI helper** (never authorizes clicks alone) |
| **Subtitle parsing (`pysubs2` / `srt`)** | MIT | Read/shift/style/validate SRT & ASS files | **Adopt** (tiny pure-Python dependency) |

### Editor Automation Adapters
| Adapter | License | Best Fit | Limitation |
|---|---|---|---|
| **Blender Python API (`bpy`)** | GPL-3.0+ | Blender VSE programmatic timelines | Runs inside Blender process (`blender --background --python`) |
| **DaVinci Resolve Python/Lua** | Proprietary API | Resolve timeline automation (when licensed/installed) | Studio edition required for external scripting in recent versions |
| **Premiere Pro UXP / ExtendScript** | Proprietary API | Premiere plugin automation | Requires licensed Creative Cloud install |
| **After Effects ExtendScript / `aerender`** | Proprietary API | Template-driven motion graphics renders | Headless render via `aerender.exe` only when licensed |
| **OBS Python/Lua + WebSocket v5** | GPL-2.0+ | Automated synthetic capture & scene switching | Localhost WebSocket auth required |
| **Appium WinCore** | Apache-2.0 | Unattended native Win32/UIA3/MSAA/WebView2 GUI testing | Requires Node 24.15+, Appium 4, unlocked desktop |
| **Microsoft WinApp CLI** | MIT | Read-only UIA tree, typed searches, screenshots, MP4/frames | Public preview; read-only passive observer |
| **pywinauto** | BSD-3-Clause | Independent Win32/UIA control verification & graceful close | Owner-drawn/Qt canvases may expose 0 controls (e.g. Filmora) |
| **Playwright CDP** | Apache-2.0 | Chromium/WebView2 renderer DOM/JS inspection | Requires explicitly enabled local debug port |

---

## Part 3 — Desktop UI Testing vs Binary Source Recovery (Phase 8)

- **Keep them strictly separate:**
  - `source-batch` / `source-benchmark` / `source-extract` inspect **static files on disk** (read-only; never launch/install/uninstall apps; never use UI selectors).
  - `auto-test` / `desktop-video-editor-batch.ps1` / `winapp-cli` / `pywinauto` / Appium WinCore exercise the **live desktop UI** on disposable synthetic projects.
  - `sysinternals-procmon` remains **explicit opt-in only** because raw PML captures can contain private paths and unrelated host activity.
- **Honest maturity rule:** A passive run without a version-pinned YAML scenario and `ffprobe`-validated local export is **L1/L2 (`partial` for workflow)** — never L3. Never invent UI selectors.
