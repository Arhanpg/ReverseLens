#!/usr/bin/env bash
set -eo pipefail

APP="$1"
if [[ "$APP" != "CapCut" && "$APP" != "Filmora" && "$APP" != "Blender" ]]; then
  echo "Usage: bash scripts/desktop-app-lab.sh {CapCut|Filmora|Blender} [--procmon] [--keep]" >&2
  exit 2
fi
shift || true

SCRIPT_DIR="$(cd -- "$(dirname -- "$0")" && pwd)"
PS_SCRIPT="$SCRIPT_DIR/desktop-app-lab.ps1"
if command -v cygpath >/dev/null 2>&1; then
  PS_SCRIPT_WIN="$(cygpath -w "$PS_SCRIPT")"
elif command -v wslpath >/dev/null 2>&1; then
  PS_SCRIPT_WIN="$(wslpath -w "$PS_SCRIPT")"
else
  PS_SCRIPT_WIN="$PS_SCRIPT"
fi

PS_EXE="$(command -v powershell.exe || command -v powershell || true)"
if [[ -z "$PS_EXE" ]]; then
  echo "Windows PowerShell is not available. Run the .ps1 script from a native Windows PowerShell terminal." >&2
  exit 3
fi

RUNNER_ARGS=(-NoProfile -ExecutionPolicy Bypass -File "$PS_SCRIPT_WIN" -App "$APP")
for flag in "$@"; do
  case "$flag" in
    --procmon) RUNNER_ARGS+=(-CaptureProcmon) ;;
    --keep) RUNNER_ARGS+=(-KeepApplicationInstalled) ;;
    *) echo "Unknown option: $flag" >&2; exit 2 ;;
  esac
done

"$PS_EXE" "\${RUNNER_ARGS[@]}"
