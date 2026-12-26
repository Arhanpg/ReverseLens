# ReverseLens Windows Desktop Runner

This component runs on the **Windows host**, not inside the Linux Docker worker. It attaches to the real interactive desktop and saves a structured local evidence bundle under `desktop-reports/<application-id>/<session-id>/`.

## Central Catalog & Profiles

- `config/desktop_targets.yaml` — single source of truth for **23 Windows desktop applications** across 5 categories (`video-editing`, `image-editing`, `media-audio-recording`, `development`, `utilities-engineering`).
- `config/test_profiles.yaml` — **10 application-specific test profiles**.
- Full verified matrix: [`../docs/phase-10/APPLICATION_TEST_MATRIX.md`](../docs/phase-10/APPLICATION_TEST_MATRIX.md).

## Engines

1. **Microsoft WinApp CLI (`winapp-cli`)**: `status.json`, `ui-tree.json`, `screenshot.png`, `recording.mp4`, command logs, and CLI version.
2. **pywinauto (`pywinauto`)**: independent UIA/Win32 window (`windows.json`) and control (`controls.json`) inventory.
3. **PE metadata inspector (`pefile`)**: SHA-256, architecture, headers, image base, entry point RVA, subsystem, section sizes/entropy, and import DLL names (`pe-inventory.json`). Not a source-code decompiler.
4. **Sysinternals Process Monitor (`sysinternals-procmon`)**: optional bounded, explicit opt-in PML trace (`capture.pml`). Windows 11 build 22000+ only; unfiltered/system-wide unless operator applies filters.

## Quick Start

```powershell
# Install runner package and optional desktop deps
py -m pip install -e ".\desktop-runner[test]"

# Inspect host and registry health
py -m reverselens_desktop doctor
py -m reverselens_desktop validate-registry

# List registered applications
.\scripts\desktop-app-lab.ps1 -List
.\scripts\desktop-app-lab.ps1 -List -Category video-editing

# Inspect a preinstalled app safely (never invokes WinGet)
.\scripts\desktop-app-lab.ps1 -App blender -PreinstalledOnly
```

Git Bash / WSL equivalent:

```bash
bash scripts/desktop-app-lab.sh --list
bash scripts/desktop-app-lab.sh --list --category video-editing
bash scripts/desktop-app-lab.sh blender --preinstalled-only
bash scripts/desktop-app-lab.sh premiere-pro --preinstalled-only
bash scripts/desktop-app-lab.sh capcut --duration 30 --keep
bash scripts/desktop-app-lab.sh capcut --preinstalled-only --procmon
```

## Tests

```powershell
py -m pytest .\desktop-runner\tests -q
py -m compileall -q .\desktop-runner\reverselens_desktop
```

## Safety & Privacy

- Pre-existing installations and vendor-managed apps (`preinstalled_only`) are never uninstalled.
- Automatic uninstall runs only when all six ownership, policy, `--keep`, graceful-close, and package-match checks pass.
- No process is ever force-killed.
- Keep screenshots, recordings, raw UI trees, and PML files local; never commit them to Git.
