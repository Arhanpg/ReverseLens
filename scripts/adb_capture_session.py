#!/usr/bin/env python3
"""Capture an authorized Android game session with screenshots, UI hierarchy and ad events.

The operator manually navigates the app. This script does not click ads, make
purchases, bypass consent, inject code, or capture unfiltered logcat.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

AD_KEYWORDS = re.compile(
    r"(?i)(admob|google.?mobile.?ads|gma_sdk|app.?lovin|maxsdk|"
    r"ironsource|levelplay|unity.?ads|audience.?network|facebook.?ads|"
    r"pangle|inmobi|mintegral|vungle|rewarded.?ad|interstitial.?ad|"
    r"banner.?ad|native.?ad|onadloaded|onadimpression|onuserEarnedReward|"
    r"onAdFailedToLoad|onAdFailedToShow|onAdShowedFullScreenContent|"
    r"onAdRevenuePaid|impression|rewarded_video)"
)
EVENT_RULES = [
    ("reward_earned", re.compile(r"(?i)(onuserEarnedReward|reward.*earned|user.*rewarded|onRewardedVideoAdRewarded)")),
    ("impression", re.compile(r"(?i)(onAdImpression|impression.*record|impression.*paid|onAdRevenuePaid)")),
    ("show", re.compile(r"(?i)(onAdShowedFullScreenContent|show.*rewarded|show.*interstitial|display.*ad|ad.*shown|onRewardedVideoAdShow)")),
    ("load_failed", re.compile(r"(?i)(onAdFailedToLoad|onAdFailedToShow|failed.*load|load.*failed|no.?fill|error.*ad)")),
    ("loaded", re.compile(r"(?i)(onAdLoaded|loaded.*rewarded|loaded.*interstitial|ad.*loaded|load.*success)")),
    ("request", re.compile(r"(?i)(loadAd\(|request.*ad|fetch.*ad|ad.*request|load.*rewarded)")),
    ("click", re.compile(r"(?i)(onAdClicked|ad.*clicked|click.*ad)")),
]
SECRET_RE = re.compile(
    r"(?i)(authorization:\s*bearer\s+)[A-Za-z0-9._~+/-]+|"
    r"((?:token|secret|api[_-]?key|password)\s*[:=]\s*)[\"']?[^\"'\s,;]{6,}"
)
URL_QUERY_RE = re.compile(r"(https?://[^\s\"'<>?]+)\?[^\s\"'<>]+")
UI_AD_TEXT = re.compile(
    r"(?i)(\bads?\b|reward(ed)?|watch\s+(an?\s+)?video|free\s+(coins?|life|reward|continue)|"
    r"continue\s+free|remove\s+ads|bonus\s+video)"
)
UI_AD_RESOURCE = re.compile(r"(?i)(adview|bannerad|nativead|interstitial|rewarded)")


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def classify_event(line: str) -> tuple[str, str] | None:
    """Return (event_type, matched_keyword) for a likely ad lifecycle log line."""
    if not AD_KEYWORDS.search(line):
        return None
    for name, pattern in EVENT_RULES:
        match = pattern.search(line)
        if match:
            return name, match.group(0)[:100]
    return "ad_related_unclassified", AD_KEYWORDS.search(line).group(0)[:100]


def redact_log_line(line: str, limit: int = 700) -> str:
    value = SECRET_RE.sub(r"\1[REDACTED]", line)
    value = URL_QUERY_RE.sub(r"\1?[REDACTED]", value)
    value = re.sub(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", "[EMAIL]", value)
    return value.strip()[:limit]


def parse_log_epoch(line: str) -> float | None:
    first = line.split(maxsplit=1)[0] if line.strip() else ""
    try:
        value = float(first)
        return value if 1_000_000_000 <= value <= 10_000_000_000 else None
    except ValueError:
        return None




def extract_ad_ui_candidates(xml_bytes: bytes, state: str, checkpoint: str) -> list[dict]:
    """Extract possible ad/reward affordances and their on-screen bounds from UIAutomator XML."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return []
    rows = []
    for node in root.iter():
        attrs = node.attrib
        text_value = attrs.get("text", "")
        desc = attrs.get("content-desc", "")
        resource_id = attrs.get("resource-id", "")
        class_name = attrs.get("class", "")
        joined = " ".join((text_value, desc, resource_id, class_name))
        matched_text = UI_AD_TEXT.search(joined)
        matched_resource = UI_AD_RESOURCE.search(resource_id + " " + class_name)
        if not matched_text and not matched_resource:
            continue
        rows.append({
            "checkpoint": checkpoint,
            "state": state,
            "text": text_value[:200],
            "content_desc": desc[:200],
            "resource_id": resource_id[:300],
            "class": class_name[:200],
            "bounds": attrs.get("bounds", "")[:100],
            "clickable": attrs.get("clickable", ""),
            "enabled": attrs.get("enabled", ""),
            "evidence_type": "ui_text_or_view_id_candidate",
        })
    return rows


def placement_summary(candidates: list[dict]) -> dict:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in candidates:
        grouped[row.get("state", "unlabeled")].append(row)
    return {
        "schema_version": "1.0.0",
        "candidate_count": len(candidates),
        "by_state": [
            {"state": state, "candidate_count": len(rows),
             "unique_resource_ids": sorted({r["resource_id"] for r in rows if r["resource_id"]})}
            for state, rows in sorted(grouped.items())
        ],
        "interpretation": (
            "Candidates are UI hierarchy text/resource-id matches. Bounds are device coordinates "
            "from this checkpoint. Confirm each candidate against the paired screenshot; games may "
            "render ad surfaces in non-accessible custom views."
        ),
    }


def frequency_summary(events: list[dict]) -> dict:
    grouped: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in events:
        grouped[(row.get("state", "unlabeled"), row.get("event_type", "unknown"))].append(
            float(row.get("epoch_seconds", 0) or 0)
        )
    details = []
    for (state, event_type), timestamps in sorted(grouped.items()):
        timestamps.sort()
        intervals = [round(b - a, 3) for a, b in zip(timestamps, timestamps[1:])]
        details.append({
            "state": state,
            "event_type": event_type,
            "count": len(timestamps),
            "mean_interval_seconds": round(sum(intervals) / len(intervals), 3) if intervals else None,
            "min_interval_seconds": min(intervals) if intervals else None,
            "max_interval_seconds": max(intervals) if intervals else None,
        })
    return {
        "schema_version": "1.0.0",
        "event_count": len(events),
        "groups": details,
        "interpretation": (
            "Counts reflect only matched ad-related logcat lines collected during this session. "
            "They are not guaranteed to equal SDK requests, served ads, impressions, or billing events."
        ),
    }


def run_adb(adb: str, args: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run([adb, *args], capture_output=True, text=True, timeout=timeout, check=False)


def require_device(adb: str) -> str:
    result = run_adb(adb, ["devices"])
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "adb devices failed")
    devices = [
        line.split("\t", 1)[0] for line in result.stdout.splitlines()[1:]
        if "\tdevice" in line
    ]
    if len(devices) != 1:
        raise RuntimeError(
            f"Expected exactly one authorized adb device; found {len(devices)}. "
            "Connect one test device or set the ADB_SERIAL option."
        )
    return devices[0]


def _top_activity(adb: str, serial: str) -> str:
    result = run_adb(adb, ["-s", serial, "shell", "dumpsys", "activity", "activities"])
    if result.returncode:
        return ""
    for line in result.stdout.splitlines():
        if "mResumedActivity" in line or "topResumedActivity" in line:
            return line.strip()[:700]
    return ""


class AdLogCollector(threading.Thread):
    def __init__(self, adb: str, serial: str, stop: threading.Event,
                 events: list[dict], state_ref: dict, lock: threading.Lock):
        super().__init__(daemon=True)
        self.adb, self.serial, self.stop = adb, serial, stop
        self.events, self.state_ref, self.lock = events, state_ref, lock
        self.errors: list[str] = []
        self.process: subprocess.Popen | None = None

    def run(self) -> None:
        command = [self.adb, "-s", self.serial, "logcat", "-v", "epoch"]
        try:
            self.process = subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, errors="replace", bufsize=1,
            )
            assert self.process.stdout is not None
            while not self.stop.is_set():
                line = self.process.stdout.readline()
                if not line:
                    if self.process.poll() is not None:
                        break
                    time.sleep(0.05)
                    continue
                classified = classify_event(line)
                if classified is None:
                    continue
                event_type, keyword = classified
                epoch = parse_log_epoch(line) or time.time()
                with self.lock:
                    state = self.state_ref.get("state", "unlabeled")
                self.events.append({
                    "captured_at_utc": utc_now(),
                    "epoch_seconds": round(epoch, 3),
                    "state": state,
                    "event_type": event_type,
                    "matched_keyword": keyword,
                    "log_line": redact_log_line(line),
                })
        except Exception as exc:
            self.errors.append(f"{type(exc).__name__}: {exc}")
        finally:
            if self.process and self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", help="Optional Android package to launch before manual exploration.")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--adb", default="adb")
    parser.add_argument("--serial", default=None, help="ADB device serial; required when more than one device is attached.")
    parser.add_argument("--no-ui-dump", action="store_true",
                        help="Skip uiautomator hierarchy dumps (screenshots and activity are still captured).")
    args = parser.parse_args()

    try:
        device_result = run_adb(args.adb, ["devices"])
        if device_result.returncode:
            raise RuntimeError(device_result.stderr.strip() or "adb devices failed")
        devices = [
            line.split("\t", 1)[0] for line in device_result.stdout.splitlines()[1:]
            if "\tdevice" in line
        ]
        serial = args.serial or (devices[0] if len(devices) == 1 else None)
        if not serial or serial not in devices:
            raise RuntimeError(
                f"Choose one authorized device. Connected devices: {devices!r}"
            )
    except (OSError, RuntimeError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    root = args.output_dir.resolve()
    shots = root / "screenshots"
    ui_dir = root / "ui-hierarchy"
    shots.mkdir(parents=True, exist_ok=True)
    ui_dir.mkdir(parents=True, exist_ok=True)

    if args.package:
        launched = run_adb(args.adb, ["-s", serial, "shell", "monkey", "-p", args.package,
                                      "-c", "android.intent.category.LAUNCHER", "1"])
        if launched.returncode:
            print("[WARN] App launch failed; open it manually on the test device.")

    print("[INFO] Manually navigate the test app on the authorized device.")
    print("[INFO] At every screen/state, enter a short state label (for example lobby, gameplay, result, rewarded_offer).")
    print("[INFO] Enter 'done' when finished. This tool will not click ads or purchases.")
    stop = threading.Event()
    lock = threading.Lock()
    state_ref = {"state": "unlabeled"}
    events: list[dict] = []
    collector = AdLogCollector(args.adb, serial, stop, events, state_ref, lock)
    collector.start()
    checkpoints: list[dict] = []
    ui_candidates: list[dict] = []
    try:
        while True:
            label = input("state> ").strip()
            if label.lower() in {"done", "exit", "quit"}:
                break
            if not label:
                print("[WARN] Enter a short state label.")
                continue
            safe_label = re.sub(r"[^A-Za-z0-9_-]+", "_", label)[:50] or "state"
            now = dt.datetime.now(dt.timezone.utc)
            stamp = now.strftime("%Y%m%dT%H%M%S_%fZ")
            with lock:
                state_ref["state"] = label[:100]
            screenshot_name = f"{stamp}_{safe_label}.png"
            screenshot_path = shots / screenshot_name
            binary = subprocess.run(
                [args.adb, "-s", serial, "exec-out", "screencap", "-p"],
                capture_output=True, timeout=60, check=False,
            )
            if binary.returncode == 0 and binary.stdout.startswith(b"\x89PNG"):
                screenshot_path.write_bytes(binary.stdout)
            else:
                screenshot_name = ""

            ui_name = ""
            if not args.no_ui_dump:
                remote = "/sdcard/window.xml"
                dumped = run_adb(args.adb, ["-s", serial, "shell", "uiautomator", "dump", remote], timeout=45)
                if dumped.returncode == 0:
                    pulled = subprocess.run(
                        [args.adb, "-s", serial, "exec-out", "cat", remote],
                        capture_output=True, timeout=30, check=False,
                    )
                    if pulled.returncode == 0 and pulled.stdout:
                        ui_name = f"{stamp}_{safe_label}.xml"
                        (ui_dir / ui_name).write_bytes(pulled.stdout)
                        ui_candidates.extend(extract_ad_ui_candidates(
                            pulled.stdout, label[:100], stamp
                        ))
                run_adb(args.adb, ["-s", serial, "shell", "rm", "-f", remote], timeout=10)

            checkpoint = {
                "captured_at_utc": now.isoformat(timespec="milliseconds"),
                "epoch_seconds": now.timestamp(),
                "state": label[:100],
                "activity": _top_activity(args.adb, serial),
                "screenshot": f"screenshots/{screenshot_name}" if screenshot_name else None,
                "ui_hierarchy": f"ui-hierarchy/{ui_name}" if ui_name else None,
            }
            checkpoints.append(checkpoint)
            print(f"[CAPTURED] {label}: screenshot={'yes' if screenshot_name else 'no'}, UI dump={'yes' if ui_name else 'no'}")
    except KeyboardInterrupt:
        print("\n[INFO] Stopping capture.")
    finally:
        stop.set()
        if collector.process and collector.process.poll() is None:
            collector.process.terminate()
        collector.join(timeout=8)

    (root / "timeline.json").write_text(json.dumps(checkpoints, indent=2), encoding="utf-8")
    with (root / "timeline.csv").open("w", newline="", encoding="utf-8") as handle:
        fields = ["captured_at_utc", "epoch_seconds", "state", "activity", "screenshot", "ui_hierarchy"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(checkpoints)

    (root / "ad-events.json").write_text(json.dumps(events, indent=2), encoding="utf-8")
    with (root / "ad-events.csv").open("w", newline="", encoding="utf-8") as handle:
        fields = ["captured_at_utc", "epoch_seconds", "state", "event_type",
                  "matched_keyword", "log_line"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(events)

    summary = frequency_summary(events)
    summary["checkpoint_count"] = len(checkpoints)
    summary["collector_errors"] = collector.errors
    summary["device_serial"] = serial
    (root / "frequency-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (root / "placement-summary.json").write_text(
        json.dumps(placement_summary(ui_candidates), indent=2), encoding="utf-8"
    )
    with (root / "ad-ui-elements.csv").open("w", newline="", encoding="utf-8") as handle:
        fields = ["checkpoint", "state", "text", "content_desc", "resource_id",
                  "class", "bounds", "clickable", "enabled", "evidence_type"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(ui_candidates)
    print(f"[DONE] Checkpoints: {len(checkpoints)}; matched ad-related log lines: {len(events)}; UI candidates: {len(ui_candidates)}")
    print("[DONE] Screenshots, UI hierarchy, timeline and frequency summary written to", root)
    print("[NOTE] No matching logcat callbacks does not prove no ad was displayed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
