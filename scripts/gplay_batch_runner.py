#!/usr/bin/env python3
"""Download free Android APKs via gplay-cli, run ReverseLens engines, retain compact outputs, and delete APKs."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "worker") not in sys.path:
    sys.path.insert(0, str(ROOT / "worker"))

from reverselens_worker.security import sha256_file  # noqa: E402
from scripts.batch_analyze_apks import (  # noqa: E402
    CORE_APK_ENGINES,
    analyze_single_apk,
    refresh_reports,
    write_json,
)


def find_split_apks(download_dir: Path) -> tuple[Path, list[dict]]:
    apks = sorted(download_dir.rglob("*.apk"))
    if not apks:
        raise RuntimeError(f"No .apk files found under {download_dir}")
    inventory = [
        {"name": p.name, "size_bytes": p.stat().st_size, "sha256": sha256_file(p)}
        for p in apks
    ]
    base = next((p for p in apks if "_base.apk" in p.name.lower() or p.name.lower() == "base.apk"), None)
    if base is None:
        non_config = [p for p in apks if "_config." not in p.name.lower()]
        base = max(non_config or apks, key=lambda p: p.stat().st_size)
    return base, inventory


def run_gplay_download(package_id: str, dest_dir: Path, timeout: int = 600) -> Path:
    if dest_dir.exists():
        shutil.rmtree(dest_dir, ignore_errors=True)
    dest_dir.mkdir(parents=True, exist_ok=True)
    cmd = ["gplay-cli", "download", package_id, "--no-bundle", "-o", str(dest_dir)]
    proc = subprocess.run(cmd, text=True, capture_output=True, timeout=timeout, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"gplay-cli failed for {package_id} (rc={proc.returncode}): "
            f"{(proc.stdout + proc.stderr)[-800:].strip()}"
        )
    return dest_dir


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--download-root", default=Path("/var/tmp/gplay_dl"), type=Path)
    parser.add_argument("--scratch-dir", default=Path("/var/tmp/reverselens_games_scratch"), type=Path)
    parser.add_argument("--targets", nargs="+", required=True, help="Entries formatted as package_id:Slug")
    parser.add_argument("--raw-retention", choices=["compact", "archive", "directory"], default="compact")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    args.download_root.mkdir(parents=True, exist_ok=True)
    args.scratch_dir.mkdir(parents=True, exist_ok=True)

    summary_rows: list[dict] = []
    for spec in args.targets:
        if ":" not in spec:
            raise ValueError(f"Expected package_id:Slug, got {spec!r}")
        package_id, slug = spec.split(":", 1)
        manifest_path = args.output_dir / slug / "run-manifest.json"
        if manifest_path.is_file() and not args.force:
            try:
                existing = json.loads(manifest_path.read_text(encoding="utf-8"))
                statuses = {eid: existing.get("engines", {}).get(eid, {}).get("status") for eid in CORE_APK_ENGINES}
                if all(st in {"succeeded", "incompatible", "partial"} for st in statuses.values()):
                    print(f"[SKIP] {slug} ({package_id}) already complete: {statuses}")
                    summary_rows.append({"slug": slug, "package_id": package_id, "status": "skipped_complete"})
                    continue
            except (OSError, json.JSONDecodeError):
                pass

        dl_dir = args.download_root / slug
        t0 = time.monotonic()
        try:
            print(f"\n[DL]   Downloading {package_id} -> {slug} ...")
            run_gplay_download(package_id, dl_dir)
            base_apk, split_inventory = find_split_apks(dl_dir)
            total_dl_bytes = sum(item["size_bytes"] for item in split_inventory)
            print(
                f"[DL]   Ready: base={base_apk.name} ({base_apk.stat().st_size/(1024*1024):.1f} MiB), "
                f"splits={len(split_inventory)} (total {total_dl_bytes/(1024*1024):.1f} MiB)"
            )
            apk_out_dir = args.output_dir / slug
            apk_out_dir.mkdir(parents=True, exist_ok=True)
            write_json(apk_out_dir / "split-inventory.json", {
                "package_id": package_id,
                "base_apk": base_apk.name,
                "split_count": len(split_inventory),
                "total_bytes": total_dl_bytes,
                "splits": split_inventory,
            })

            manifest = analyze_single_apk(
                base_apk,
                f"gplay:{package_id}",
                slug,
                args.output_dir,
                args.scratch_dir,
                CORE_APK_ENGINES,
                delete_apk=False,
                force=args.force,
                raw_retention=args.raw_retention,
            )
            manifest["package_id"] = package_id
            manifest["split_count"] = len(split_inventory)
            manifest["total_download_bytes"] = total_dl_bytes
            write_json(manifest_path, manifest)
            refresh_reports(args.output_dir)

            elapsed_s = time.monotonic() - t0
            summary_rows.append({
                "slug": slug,
                "package_id": package_id,
                "status": "completed",
                "elapsed_s": round(elapsed_s, 1),
            })
            print(f"[DONE] {slug} finished in {elapsed_s/60:.1f} min")
        except Exception as exc:
            print(f"[ERR]  {slug} ({package_id}) failed: {type(exc).__name__}: {exc}")
            summary_rows.append({
                "slug": slug,
                "package_id": package_id,
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}",
            })
        finally:
            if dl_dir.exists():
                shutil.rmtree(dl_dir, ignore_errors=True)
                print(f"[DEL]  Deleted downloaded APK(s) for {slug}")
            shutil.rmtree(args.scratch_dir / slug, ignore_errors=True)

    refresh_reports(args.output_dir)
    print("\n=== GPlay Batch Summary ===")
    print(json.dumps(summary_rows, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
