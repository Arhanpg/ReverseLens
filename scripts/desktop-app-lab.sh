#!/usr/bin/env bash
set -eo pipefail

usage() {
  cat <<'EOF'
ReverseLens Universal Desktop App Lab (registry-driven)

Usage:
  bash scripts/desktop-app-lab.sh --list [--category <category>]
  bash scripts/desktop-app-lab.sh <application-id> [options]

Options:
  --list                 List all registered applications from desktop_targets.yaml
  --category <name>      Filter --list output to a single category
  --duration <seconds>   Recording/Procmon duration (1..180, default: 12)
  --procmon              Opt into bounded Procmon capture (Windows 11+)
  --keep                 Keep newly installed application after testing
  --preinstalled-only    Never invoke WinGet install/uninstall
  --install-if-missing   Install verified WinGet package if missing
  --non-interactive      Do not wait for Enter prompt
  --help, -h             Show this help
EOF
}

if [[ $# -eq 0 ]]; then
  usage >&2
  exit 2
fi

APP=""
LIST_MODE=0
CATEGORY=""
DURATION=""
KEEP=0
PROCMON=0
PREINSTALLED_ONLY=0
INSTALL_IF_MISSING=0
NON_INTERACTIVE=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --help|-h)
      usage
      exit 0
      ;;
    --list)
      LIST_MODE=1
      shift
      ;;
    --category)
      if [[ $# -lt 2 ]]; then
        echo "Missing value for --category" >&2
        exit 2
      fi
      CATEGORY="$2"
      shift 2
      ;;
    --duration)
      if [[ $# -lt 2 || ! "$2" =~ ^[0-9]+$ ]]; then
        echo "--duration requires an integer between 1 and 180" >&2
        exit 2
      fi
      DURATION="$2"
      shift 2
      ;;
    --keep)
      KEEP=1
      shift
      ;;
    --procmon)
      PROCMON=1
      shift
      ;;
    --preinstalled-only)
      PREINSTALLED_ONLY=1
      shift
      ;;
    --install-if-missing)
      INSTALL_IF_MISSING=1
      shift
      ;;
    --non-interactive)
      NON_INTERACTIVE=1
      shift
      ;;
    --*)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
    *)
      if [[ -n "$APP" ]]; then
        echo "Unexpected extra argument: $1" >&2
        exit 2
      fi
      APP="$1"
      shift
      ;;
  esac
done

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

RUNNER_ARGS=(-NoProfile -ExecutionPolicy Bypass -File "$PS_SCRIPT_WIN")
if [[ $LIST_MODE -eq 1 ]]; then
  RUNNER_ARGS+=(-List)
  if [[ -n "$CATEGORY" ]]; then
    RUNNER_ARGS+=(-Category "$CATEGORY")
  fi
else
  if [[ -z "$APP" ]]; then
    echo "Provide an application ID or --list." >&2
    usage >&2
    exit 2
  fi
  RUNNER_ARGS+=(-App "$APP")
  if [[ -n "$DURATION" ]]; then
    RUNNER_ARGS+=(-DurationSeconds "$DURATION")
  fi
  if [[ $PROCMON -eq 1 ]]; then RUNNER_ARGS+=(-CaptureProcmon); fi
  if [[ $KEEP -eq 1 ]]; then RUNNER_ARGS+=(-KeepApplicationInstalled); fi
  if [[ $PREINSTALLED_ONLY -eq 1 ]]; then RUNNER_ARGS+=(-PreinstalledOnly); fi
  if [[ $INSTALL_IF_MISSING -eq 1 ]]; then RUNNER_ARGS+=(-InstallIfMissing); fi
  if [[ $NON_INTERACTIVE -eq 1 ]]; then RUNNER_ARGS+=(-NonInteractive); fi
fi

"$PS_EXE" "${RUNNER_ARGS[@]}"
