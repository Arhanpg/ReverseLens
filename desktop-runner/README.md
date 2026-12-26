# ReverseLens Windows Desktop Runner

This component must run on the **Windows host**, not inside the existing Linux Docker worker. It attaches to the real interactive desktop and stores a local evidence bundle.

## Engines

1. Microsoft WinApp CLI (primary UIA engine): status, accessible UI tree, properties, screenshots and H.264 recordings. Supports Win32, WPF, WinForms, WinUI 3 and Electron UI surfaces where the app exposes UI Automation.
2. pywinauto (UIA fallback): independent inventory of accessible windows and controls.
3. pefile (static PE inspector): hashes executable/DLL files and records PE headers, sections, entry point, subsystem and imported DLLs.
4. Sysinternals Process Monitor (optional): short, explicit opt-in PML trace. Current Procmon 4.21 documentation lists Windows 11+. It is marked unsupported on Windows 10.

This is authorized UI/runtime and binary-metadata analysis. It does not recover proprietary source code, bypass DRM/licensing/account controls, or extract private user content.

## Install

Run in PowerShell from the repository root:

~~~powershell
winget install --id Microsoft.WinAppCLI --source winget --accept-source-agreements --accept-package-agreements
py -m pip install -e .\desktop-runner
py -m reverselens_desktop doctor
~~~

WinApp CLI is currently public preview; record its version in every test bundle. If WinGet cannot find the package on a machine, check `winget source update` and `winget search WinAppCLI`, or install the verified release asset from the official [WinApp CLI releases](https://github.com/microsoft/winappCli/releases).

## Manual inspection

Launch the app yourself and complete any first-run prompts. Then run:

~~~powershell
py -m reverselens_desktop inspect --app "CapCut" --process "CapCut" --out .\desktop-reports\capcut --duration 12
py -m reverselens_desktop inspect --app "Wondershare Filmora" --process "Filmora" --out .\desktop-reports\filmora --duration 12
py -m reverselens_desktop inspect --app "Blender" --process "blender" --out .\desktop-reports\blender --duration 12
~~~

If the process name differs, inspect Task Manager's Details tab or use Get-Process.

## Run the install / inspect / uninstall lab

~~~powershell
.\scripts\desktop-app-lab.ps1 -App CapCut
.\scripts\desktop-app-lab.ps1 -App Filmora
.\scripts\desktop-app-lab.ps1 -App Blender
~~~

From Git Bash or WSL, the wrapper delegates installation/inspection to native Windows PowerShell (the UIA runner itself still executes on Windows):

~~~bash
bash scripts/desktop-app-lab.sh CapCut
bash scripts/desktop-app-lab.sh Filmora
bash scripts/desktop-app-lab.sh Blender
~~~

The script checks whether the package existed before the run, installs only if absent, prompts you to open a disposable project, runs the engines, and uninstalls only a package it installed. Use -KeepApplicationInstalled to keep a newly installed app. Existing installs are never removed.

## Tests

~~~powershell
py -m pip install -e .\desktop-runner[test]
py -m pytest .\desktop-runner\tests -q
~~~

See docs/DESKTOP_REVERSE_ENGINEERING.md for the target matrix, acceptance cases and complete test commands.

## Privacy and compatibility

- Keep the desktop unlocked for screenshots, recordings and input-injection operations.
- Procmon captures system-wide events unless an operator applies a filter profile. PML files may contain paths, usernames and unrelated app activity; review them before sharing.
- Do not commit screenshots, recordings, PML files, personal projects, app binaries or proprietary assets.
- GPU-rendered canvas surfaces may not expose their content as UIA controls; the correct result is a documented coverage limitation, not a fabricated UI tree.
