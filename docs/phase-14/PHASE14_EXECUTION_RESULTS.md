# Phase 14 — Engine Provisioning, Upstream Source Acquisition & Real App Verification

**Branch:** `phase14/engine-provisioning-20261229` (clean clone, old dirty checkout untouched)  
**Base commit:** `2f472b5` (PR #37)  
**Host:** Windows 11 build `26300` (AMD64), Python `3.14.6` + isolated Python `3.12.10` venvs (`angr`, `PyLingual`), Temurin JDK `21.0.13.102` + **`25.0.5.102`**, .NET SDK `8.0.428`, MSVC `19.44.35229.0`.

> **Truth model:** Upstream source clones are **upstream source acquisition** (not reverse engineering). Package extraction (`ASAR`), source maps, bytecode decompilation (`.java`, `.cs`, `.py`), and native pseudocode/triage (`Ghidra`, `angr`, `Reko`, `Rizin`, `DIE`, `FLOSS`, `capa`) are reported strictly in separate categories. Native pseudocode is **never** original C/C++/Rust/Go source. All raw vendor binaries, decompiled source, and full logs stay strictly local outside Git.

## 1. Phase 14B — Official Upstream Source Inventory

Shallow `--depth 1` exact-tag clones completed locally for **all 5 exact-matched installed open-source apps** plus `mlt` and `OpenTimelineIO` (canonical URLs recorded for the remaining 7 non-installed repos):

| Project | Installed | Tag / Match | Commit SHA (prefix) | License | Cloned? |
|---|---|---|---|---|---|
| `blender` | `5.3.0` | `v5.3.0` (**exact**) | `02f0899d78` | GPL-3.0-or-later | Yes (`GIT_LFS_SKIP_SMUDGE=1`) |
| `openshot-qt` | `4.3.0` | `v4.3.0` (**exact**) | `12c34afa09` | GPL-3.0-or-later | Yes |
| `shotcut` | `26.11.15` | `v26.11.15` (**exact**) | `a95318e778` | GPL-3.0-or-later | Yes |
| `vscode` | `1.151.1` | `1.151.1` (**exact**) | `5333c1dd67` | MIT | Yes |
| `FFmpeg` | `8.1.2` | `n8.1.2` (**exact**) | `38b88335f9` | LGPL-2.1+ / GPL-2.0+ | Yes |
| `mlt` | — | `v7.42.0` (latest) | `11e84ecf42` | LGPL-2.1 | Yes |
| `OpenTimelineIO` | — | `v0.18.1` (latest) | `44236713c1` | Apache-2.0 | Yes |
| `kdenlive` | — | `v26.12.0` (latest) | `21698b5ea6` | GPL-3.0 | Metadata only |
| `obs-studio` | — | `33.0.3` (latest release) | — | GPL-2.0 | Metadata only |
| `audacity` | — | `Audacity-4.0.2` (latest release) | — | GPL-3.0 | Metadata only |
| `vlc` / `gimp` / `krita` / `inkscape` | — | Canonical URLs recorded | — | LGPL/GPL | Metadata only |

## 2. Phase 14C — Engine Readiness & Fixture Verification (`18 / 18` ready)

Every `integrated` and `integrated_optional` engine in `source_engines.yaml` reports `ready=True` (only the 3 `candidate` entries `recaf`, `binary-ninja`, `retdec` remain uninstalled):

| Group | Engine | Version | Fixture Result | Notes / License |
|---|---|---|---|---|
| Built-in | `source-inventory` | ReverseLens | Passed | Read-only inventory & provenance |
| Electron | `electron-asar` | `4.3.4` | Passed | VS Code `10,226` files (`4,184` source-like) |
| JVM (A) | `vineflower` | `1.12.0` | **3/3 `.java`, 663 B** | Apache-2.0, JDK 21/25 |
| JVM (A) | `cfr` | `0.152` | **3/3 `.java`, 880 B** | MIT, JDK 21/25 |
| JVM (A) | `procyon` | `0.6.0` | **3/3 `.java`, 965 B** | Apache-2.0, JDK 21/25 |
| Python (B) | `pycdc` | `b428976097` | **2/2 `.py`, 716 B** | Built from `zrax/pycdc` with MSVC 2022 |
| Python (B) | `pylingual` | `0.1.0` | **2/2 `.py`, 970 B** | GPL-3.0, isolated Python 3.12 `uv` tool venv |
| Python (B) | `pyinstxtractor-ng` | `2026.07.03` | Runnable verified | GPL-3.0; cleanly rejected non-PyInstaller PE |
| .NET (C) | `ilspy` (`ilspycmd`) | `9.1.0.7988` | **1/1 → 2 `.cs`, 686 B** | Pinned for .NET SDK `8.0.428` (latest required .NET 9/10) |
| Android (D) | `jadx` | `1.5.7` | Runnable verified | Apache-2.0; deferred (no APK/DEX/AAB supplied) |
| Android (D) | `apktool` | `3.0.3` | Runnable verified | Apache-2.0; deferred (no APK/DEX/AAB supplied) |
| Native (E) | `ghidra` | `12.2` | **`exit=0`, 60 funcs, 43 KB** | Apache-2.0; **requires JDK 25+** (installed Temurin 25) |
| Native (E) | `rizin` | `0.9.1` | `aflj`: `exit=0`, 608 KB | LGPL-3.0; **`rz-ghidra` missing** (source-only tarball) |
| Native (E) | `angr` | `10.0.10` | **638 funcs, 3 `.c` (1.93 s)** | BSD-2-Clause; isolated Python 3.12 `uv` venv |
| Native (E) | `reko` | `0.12.5.0` | **`.c`/`.h` emitted (25.2 s)** | GPL-2.0; **fixed read-only staging bug** in this PR |
| Triage (E) | `detect-it-easy` | `4.0.0` | `exit=0`, 1.4 KB (2.77 s) | MIT; triage only |
| Triage (E) | `floss` | `3.2.0` | `exit=0`, 125 KB (160.5 s) | Apache-2.0; triage only |
| Triage (E) | `capa` | `10.0.0` | `exit=0`, 251 KB (106.7 s) | Apache-2.0; triage only |

## 3. Phase 14D / 14E — Real Application Decompilation & Quality Checks

### Android Studio (`921` JARs inventoried: `app_owned_core=169`, `app_owned_plugin=235`, `other_plugin=336`, `platform_or_bundled_lib=181`)
Head-to-head 3-engine pilot (**5 selected, 916 omitted**, 56 s):
- **CFR `0.152`:** **5 / 5** succeeded (`33` `.java` files)
- **Procyon `0.6.0`:** **5 / 5** succeeded (`31` `.java` files)
- **Vineflower `1.12.0`:** **4 / 5** succeeded (`12` `.java` files; 1 empty Kotlin/metadata JAR)

### OpenShot `4.3.0` (`3,692` `.pyc` on disk — **CPython 3.8**, magic `3413`)
- **`pycdc` (`b428976097`):** 50 selected (`3,642` omitted), **28 / 50 succeeded** (`142,330` B), **9 / 28 `ast.parse()` valid**, 22 failed
- **`PyLingual` (`0.1.0`):** 5 selected (same subset), **4 / 5 succeeded** (`14,209` B), **3 / 4 `ast.parse()` valid**, 1 timed out (180 s)

### CapCut `10.1.0.4336` (`.pyc` extracted from bundled archives)
- **`pycdc` (`b428976097`):** 30 selected of `155` detected, **27 / 30 succeeded** (`50,063` B), **23 / 27 `ast.parse()` valid**

### Real .NET CLR Assemblies (`ilspycmd 9.1.0.7988`)
- **10 / 10 succeeded** — CapCut `lyra-cli-ipc.exe` (**2 `.cs`**, 5.5 KB), Clipchamp `Microsoft.Web.WebView2.Core.Projection.dll` (**1,000 `.cs`**, 2.17 MB), and 8 VS Code PowerShell extension DLLs (including `PSReadLine.dll`: **51 `.cs`**, 553 KB).

### Native Triage & Bounded Pseudocode (NOT original source)
- **`DIE 4.0.0`:** **11 / 11** primary binaries triaged across all 8 installed apps (Filmora MSVC 19.26, CapCut MSVC 19.29/D3D11, OpenShot MinGW GCC 10.2 stripped, Shotcut MinGW debug/Authenticode, Blender MSVC 16.00, VS Code MSVC 16.00/Chromium/SQLite3, Android Studio **Rust**/GNU ld/Authenticode, Clipchamp MSVC 19.50).
- **Filmora `16.2.11.23778` (`Filmora.exe`, 36 KB launcher — 3 independent native engines):**
  - **`Ghidra 12.2` (JDK 25):** `exit=0`, **`60` functions**, `40,984 B` JSON (`81.57 s`)
  - **`angr 10.0.10`:** `exit=0`, **`178` functions**, **5 `.c` pseudocode files** (`1.73 s`)
  - **`Reko 0.12.5.0` (staged copy):** `exit=0`, **3 `.c`/`.h` files**, **`377,008 B`** (`3.05 s`)

## 4. High-Severity Adapter Bug Caught & Fixed in This PR

- **`desktop-runner/reverselens_desktop/source_recovery_addons.py` (`reko` adapter):** `reko decompile <source>` writes `<source>.reko/` **beside the input executable**, mutating target app directories and leaving ReverseLens' output directory empty. Fixed to stage a disposable copy inside `target`, remove it in `finally`, and collect emitted `.c`/`.h` files.
- **Regression test:** `test_reko_stages_disposable_copy_and_preserves_input_dir` in `desktop-runner/tests/test_source_recovery.py`.

## 5. Validation & Remaining Blockers

- `pytest desktop-runner/tests -q`: **134 passed in 30.71s** (includes 8 new Phase 14 unit tests in `test_phase14_engines.py` + `test_reko_stages_disposable_copy_and_preserves_input_dir`)
- `compileall`, `validate-registry` (**25 apps, 10 profiles**), `validate_phase0.py` (**21 schemas, 29 engines, 18 fixtures**), PowerShell parser check on `scripts/setup-source-recovery.ps1` (**0 parse errors**): **all passed**
- **Live engine-gating & metadata checks:**
  - JDK 25 positive check: `ghidra` reports `ready=True`, `tool_version=12.2`; `rizin` reports `rz_ghidra_available=False` with honest warning note.
  - JDK 21 negative check: `ghidra` reports `ready=False`, `missing_prerequisites=["ghidra_12.2_requires_jdk_25_plus (found JDK 21)"]`.
  - Live `pycdc` fixture check: `syntax_valid_count=2` (`3495` → `3.11`, `3531` → `3.12`, both `syntax_valid=True`).
- **Explicit remaining blockers (not hidden):**
  - `rz-ghidra` plugin is source-only on GitHub (not bundled in `rizin` static Windows zip), so Rizin runs CFG/analysis (`aflj`) without `pdg` pseudocode.
  - No standalone user APK/DEX/AAB was supplied for `JADX`/`Apktool` (Android Studio is an IDE, not an APK).
  - `ilspycmd` latest requires .NET SDK 9/10; pinned cleanly to .NET 8-compatible `9.1.0.7988`.
  - `Ghidra 12.2` requires JDK 25+ (documented and now enforced by `check_source_engines()`).
  - `kdenlive` remains blocked by prior `download.kde.org` TLS CA error (`0x80072f0d`, never bypassed); GUI/Appium L3 remains `0 / 25`.
  - Large full-app sweeps of `OpenShot` (`3,642` omitted `.pyc`), `Android Studio` (`916` omitted JARs), and heavy native EXEs remain intentionally bounded.

## 6. Actual Code, Config & Provisioning Changes in This PR

- `desktop-runner/reverselens_desktop/source_recovery.py`: `stdin=subprocess.DEVNULL` in `_run()`; `detect_pyc_version()` (accurate CPython 3.6–3.14 magics), `check_python_syntax()` (`ast.parse()`), `parse_java_major()` / `detect_java_major()`, `detect_ghidra_version()` / `check_ghidra_java_compatibility()`, `detect_rz_ghidra()`, `detect_dotnet_sdks()`; enriched `check_source_engines()` and `pycdc` result rows.
- `desktop-runner/reverselens_desktop/source_recovery_addons.py`: `stdin=subprocess.DEVNULL` in `_run()`; **Reko** disposable read-only staging; `pyc_magic`, `bytecode_version`, `syntax_valid`, `syntax_error`, `syntax_valid_count` on **PyLingual** rows.
- `desktop-runner/config/source_engines.yaml`: updated accurate limitations for `ilspy`, `pycdc`, `ghidra`, `rizin`, and `reko`.
- `scripts/setup-source-recovery.ps1`: added `-InstallJDK25`, `-InstallDotNet8`, `-InstallAngrVenv`, `-ToolsRoot`, automatic `ilspycmd 9.1.0.7988` pinning on .NET 8 SDK hosts, and explicit Phase 14 env setup output.
- `desktop-runner/tests/test_source_recovery.py` & `desktop-runner/tests/test_phase14_engines.py`: 9 new deterministic regression/unit tests.
