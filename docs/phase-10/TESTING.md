# Phase 10 — Testing Guide

## Automated Verification

Run from repository root in PowerShell:

```powershell
py -m pip install -e ".\desktop-runner[test]"
py -m reverselens_desktop validate-registry
py -m pytest .\desktop-runner\tests -q
py -m pytest .\tests\test_phase0_contracts.py -q
py .\scripts\validate_phase0.py
py -m compileall -q .\desktop-runner\reverselens_desktop
```

Validate PowerShell and Bash wrapper syntax:

```powershell
$errors = $null
[System.Management.Automation.Language.Parser]::ParseFile((Resolve-Path ".\scripts\desktop-app-lab.ps1"), [ref]$null, [ref]$errors) | Out-Null
if ($errors.Count -gt 0) { throw "PowerShell syntax error" }
bash -n scripts/desktop-app-lab.sh
```

Run backend tests (requires Java 21 + Maven):

```powershell
mvn -B -f backend/pom.xml test
```

## Universal CLI Smoke Commands

```powershell
py -m reverselens_desktop doctor
.\scripts\desktop-app-lab.ps1 -List
.\scripts\desktop-app-lab.ps1 -List -Category video-editing
```

```bash
bash scripts/desktop-app-lab.sh --list
bash scripts/desktop-app-lab.sh --list --category video-editing
bash scripts/desktop-app-lab.sh --list --category image-editing
bash scripts/desktop-app-lab.sh --list --category development
```

## Operator Local Test Commands (Disposable Synthetic Projects Only)

```bash
# Preinstalled-only inspection (never triggers WinGet install/uninstall)
bash scripts/desktop-app-lab.sh blender --preinstalled-only
bash scripts/desktop-app-lab.sh vscode --preinstalled-only
bash scripts/desktop-app-lab.sh android-studio --preinstalled-only
bash scripts/desktop-app-lab.sh premiere-pro --preinstalled-only
bash scripts/desktop-app-lab.sh davinci-resolve --preinstalled-only
bash scripts/desktop-app-lab.sh after-effects --preinstalled-only
bash scripts/desktop-app-lab.sh photoshop --preinstalled-only
bash scripts/desktop-app-lab.sh unity --preinstalled-only
bash scripts/desktop-app-lab.sh unreal-engine --preinstalled-only
bash scripts/desktop-app-lab.sh autocad --preinstalled-only

# Verified WinGet-capable targets (pass --install-if-missing only when you want WinGet install)
bash scripts/desktop-app-lab.sh capcut --keep
bash scripts/desktop-app-lab.sh filmora --keep
bash scripts/desktop-app-lab.sh shotcut --duration 20
bash scripts/desktop-app-lab.sh kdenlive --duration 20
bash scripts/desktop-app-lab.sh gimp --duration 15
bash scripts/desktop-app-lab.sh krita --duration 15
bash scripts/desktop-app-lab.sh inkscape --duration 15
bash scripts/desktop-app-lab.sh obs-studio --duration 15
bash scripts/desktop-app-lab.sh audacity --duration 15
bash scripts/desktop-app-lab.sh vlc --duration 12
bash scripts/desktop-app-lab.sh notepad-plus-plus --duration 10
bash scripts/desktop-app-lab.sh 7zip --duration 10
bash scripts/desktop-app-lab.sh freecad --duration 15

# Optional Process Monitor run (Windows 11 build 22000+ only)
bash scripts/desktop-app-lab.sh capcut --preinstalled-only --procmon --duration 10
```

## API-Backed Desktop Session Example

```bash
# 1. Inspect trusted catalog
curl -s http://localhost:8080/api/v1/desktop/catalog | jq .

# 2. Register a target (example: preinstalled-only Premiere Pro)
curl -s -X POST http://localhost:8080/api/v1/desktop/targets \
  -H "Content-Type: application/json" \
  -d '{
    "applicationId": "premiere-pro",
    "displayName": "Premiere Pro Disposable Lab",
    "installationMode": "preinstalled_only",
    "processNames": ["Adobe Premiere Pro"],
    "authorizationBasis": "local_training_lab",
    "authorizationReference": "Authorized local disposable test project",
    "authorizationConfirmed": true,
    "authorizationExpiresAt": "2026-12-30T00:00:00Z"
  }'
```

## Troubleshooting

- **`winapp_cli_not_installed`**: Install via `winget install --id Microsoft.WinAppCli --exact --source winget`.
- **`pywinauto_not_installed` / `pefile_not_installed`**: Install dependencies via `py -m pip install -e ".\desktop-runner"`.
- **`unsupported_platform` for Procmon**: Expected on Windows 10 (build < 22000); Procmon 4.21 requires Windows 11+.
- **`manual_close_required`**: Close open save/confirmation dialogs manually; ReverseLens never force-kills applications.
- **Ambiguous process match**: Check `process-inventory.json` and pass an explicit `--process` override to `inspect`.
