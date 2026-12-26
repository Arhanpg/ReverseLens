"""Registry-driven Windows process discovery with process-tree and ambiguity detection."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil


def _normalize_stem(value: str) -> str:
    return value.strip().lower().removesuffix(".exe")


def discover_processes(
    primary_names: list[str],
    secondary_names: list[str] | None = None,
    *,
    include_tree: bool = True,
) -> dict[str, Any]:
    """Discover exact-matched application processes without colliding on substrings.

    Returns a structured dict containing:
    - status: "matched", "ambiguous", "not_found"
    - primary_matches: list of primary process dicts
    - secondary_matches: list of secondary process dicts
    - tree: list of descendant child processes belonging to matched primary PIDs
    - processes: deduplicated combined list sorted by PID
    - ambiguous_roots: distinct unmatched-parent primary process names if ambiguous
    - errors: access/lookup errors encountered safely
    """
    primary_wanted = {_normalize_stem(n) for n in primary_names if n and n.strip()}
    secondary_wanted = {_normalize_stem(n) for n in (secondary_names or []) if n and n.strip()}
    all_rows: dict[int, dict[str, Any]] = {}
    primary_matches: list[dict[str, Any]] = []
    secondary_matches: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    if not primary_wanted and not secondary_wanted:
        return {
            "status": "not_found",
            "primary_matches": [],
            "secondary_matches": [],
            "tree": [],
            "processes": [],
            "ambiguous_roots": [],
            "errors": [{"stage": "validation", "error": "No process names provided."}],
        }

    for proc in psutil.process_iter(["pid", "ppid", "name", "exe", "create_time", "memory_info"]):
        try:
            info = proc.info
            pid = info.get("pid")
            if pid is None:
                continue
            raw_name = info.get("name") or ""
            exe = info.get("exe")
            name_stem = _normalize_stem(raw_name)
            exe_stem = _normalize_stem(Path(exe).name) if exe else ""

            match_role = None
            if name_stem in primary_wanted or (exe_stem and exe_stem in primary_wanted):
                match_role = "primary"
            elif name_stem in secondary_wanted or (exe_stem and exe_stem in secondary_wanted):
                match_role = "secondary"
            if match_role is None:
                continue

            mem = info.get("memory_info")
            row = {
                "pid": int(pid),
                "parent_pid": info.get("ppid"),
                "name": raw_name,
                "executable": exe,
                "role": match_role,
                "created_at": (
                    datetime.fromtimestamp(info["create_time"], timezone.utc).isoformat()
                    if info.get("create_time")
                    else None
                ),
                "rss_bytes": getattr(mem, "rss", None),
            }
            all_rows[int(pid)] = row
            if match_role == "primary":
                primary_matches.append(row)
            else:
                secondary_matches.append(row)
        except psutil.AccessDenied as exc:
            errors.append({"stage": "process_iter", "pid": getattr(proc, "pid", None), "error": f"AccessDenied: {exc}"})
        except (psutil.NoSuchProcess, psutil.ZombieProcess, OSError) as exc:
            errors.append({"stage": "process_iter", "pid": getattr(proc, "pid", None), "error": f"{type(exc).__name__}: {exc}"})

    primary_pids = {row["pid"] for row in primary_matches}
    tree_rows: list[dict[str, Any]] = []
    if include_tree and primary_pids:
        for pid in sorted(primary_pids):
            try:
                parent_proc = psutil.Process(pid)
                for child in parent_proc.children(recursive=True):
                    try:
                        cinfo = child.as_dict(attrs=["pid", "ppid", "name", "exe", "create_time", "memory_info"])
                        cpid = int(cinfo["pid"])
                        if cpid in all_rows:
                            continue
                        cmem = cinfo.get("memory_info")
                        crow = {
                            "pid": cpid,
                            "parent_pid": cinfo.get("ppid"),
                            "name": cinfo.get("name"),
                            "executable": cinfo.get("exe"),
                            "role": "child",
                            "created_at": (
                                datetime.fromtimestamp(cinfo["create_time"], timezone.utc).isoformat()
                                if cinfo.get("create_time")
                                else None
                            ),
                            "rss_bytes": getattr(cmem, "rss", None),
                        }
                        all_rows[cpid] = crow
                        tree_rows.append(crow)
                    except psutil.AccessDenied as exc:
                        errors.append({"stage": "process_tree", "pid": getattr(child, "pid", None), "error": f"AccessDenied: {exc}"})
                    except (psutil.NoSuchProcess, psutil.ZombieProcess, OSError):
                        continue
            except psutil.AccessDenied as exc:
                errors.append({"stage": "process_tree", "pid": pid, "error": f"AccessDenied: {exc}"})
            except (psutil.NoSuchProcess, psutil.ZombieProcess, OSError):
                continue

    # Detect ambiguity: multiple unrelated primary executable stems running simultaneously.
    root_primary_stems = sorted({
        _normalize_stem(row.get("name") or "")
        for row in primary_matches
        if row.get("parent_pid") not in primary_pids
    })
    if len(root_primary_stems) > 1:
        status = "ambiguous"
    elif primary_matches or secondary_matches:
        status = "matched"
    else:
        status = "not_found"

    combined = sorted(all_rows.values(), key=lambda item: item["pid"])
    return {
        "status": status,
        "primary_matches": sorted(primary_matches, key=lambda item: item["pid"]),
        "secondary_matches": sorted(secondary_matches, key=lambda item: item["pid"]),
        "tree": sorted(tree_rows, key=lambda item: item["pid"]),
        "processes": combined,
        "ambiguous_roots": root_primary_stems if status == "ambiguous" else [],
        "errors": errors[:100],
    }


def wait_for_target_processes(
    primary_names: list[str],
    secondary_names: list[str] | None = None,
    *,
    display_name: str = "Application",
    timeout_seconds: int = 180,
    poll_interval: float = 2.0,
) -> dict[str, Any]:
    """Poll until matching application processes start or timeout expires."""
    deadline = time.monotonic() + max(0, timeout_seconds)
    last_result: dict[str, Any] = {
        "status": "not_found",
        "primary_matches": [],
        "secondary_matches": [],
        "tree": [],
        "processes": [],
        "ambiguous_roots": [],
        "errors": [],
    }
    while True:
        last_result = discover_processes(primary_names, secondary_names)
        if last_result["status"] in {"matched", "ambiguous"}:
            return last_result
        if time.monotonic() >= deadline:
            return last_result
        time.sleep(max(0.1, poll_interval))
