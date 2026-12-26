from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .core import DesktopRunnerError, find_executable, is_windows, windows_build_number, run_inspection


def _process_names(args: argparse.Namespace) -> list[str]:
    values = [value.strip() for value in (args.process or "").split(",") if value.strip()]
    return values or [args.app]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reverselens-desktop",
        description="Inspect authorized Windows desktop applications and save a local evidence bundle.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="Check Windows host and installed desktop engines.")
    inspect = sub.add_parser("inspect", help="Inspect an already-running desktop application.")
    inspect.add_argument("--app", required=True)
    inspect.add_argument("--process", help="Comma-separated process names.")
    inspect.add_argument("--out", required=True)
    inspect.add_argument("--duration", type=int, default=12)
    inspect.add_argument("--procmon", action="store_true",
                         help="Explicitly opt into a short system-wide Procmon trace.")
    return parser


def doctor() -> dict:
    if not is_windows():
        return {"status": "unsupported_platform", "message": "Run this package on the Windows host."}
    winapp = find_executable("winapp.exe", "winapp")
    return {
        "status": "ready" if winapp else "partial",
        "platform": os.name,
        "winapp_cli": winapp or "missing - install Microsoft.winappcli",
        "procmon": find_executable("Procmon64.exe", "Procmon.exe", "procmon64.exe", "procmon.exe") or "optional - not installed",
        "pywinauto": _module_available("pywinauto"),
        "pefile": _module_available("pefile"),
        "note": "Current Procmon 4.21 is documented for Windows 11 build 22000+; the adapter is disabled on older builds.",
    }


def _module_available(name: str) -> bool:
    try:
        __import__(name)
        return True
    except ImportError:
        return False


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "doctor":
            result = doctor()
        else:
            result = run_inspection(args.app, _process_names(args),
                Path(args.out).expanduser().resolve(),
                duration_seconds=args.duration, capture_procmon=args.procmon)
        print(json.dumps(result, indent=2))
        return 0 if result.get("status") not in {"failed", "unsupported_platform"} else 1
    except DesktopRunnerError as exc:
        print(f"ReverseLens Desktop: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Interrupted; inspect the output directory for partial evidence.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
