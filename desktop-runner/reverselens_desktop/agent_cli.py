from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path

from .agent import run_agent
from .core import DesktopRunnerError


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the ReverseLens Windows desktop host agent.")
    parser.add_argument("--api", default=os.getenv("REVERSE_LENS_API_URL","http://localhost:8080"))
    parser.add_argument("--token", default=os.getenv("REVERSE_LENS_WORKER_TOKEN"))
    parser.add_argument("--workspace", default=os.getenv("REVERSE_LENS_DESKTOP_WORKSPACE",r"C:\ReverseLens\desktop-workspace"))
    parser.add_argument("--poll-seconds", type=int, default=5)
    args = parser.parse_args()
    if not args.token:
        parser.error("Provide --token or REVERSE_LENS_WORKER_TOKEN.")
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    try:
        run_agent(args.api,args.token,Path(args.workspace),args.poll_seconds)
    except DesktopRunnerError as exc:
        parser.exit(2,f"ReverseLens desktop agent: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
