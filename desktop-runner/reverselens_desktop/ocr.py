"""Optional local OCR over screenshots. OCR is evidence/locator suggestion, never click authority."""
from __future__ import annotations

import csv
import io
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any


def tesseract_capture(screenshot: Path, output_dir: Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    exe = shutil.which("tesseract")
    if not exe:
        return {"status": "unavailable", "reason": "tesseract_not_installed"}
    if not screenshot.is_file():
        return {"status": "blocked", "reason": "screenshot_missing"}
    try:
        result = subprocess.run(
            [exe, str(screenshot), "stdout", "-l", "eng", "--psm", "11", "tsv"],
            capture_output=True, text=True, errors="replace",
            timeout=90, check=False, shell=False,
        )
        if result.returncode != 0:
            return {"status": "failed", "return_code": result.returncode, "stderr": result.stderr[-2000:]}
        rows = []
        reader = csv.DictReader(io.StringIO(result.stdout), delimiter="\t")
        for row in reader:
            try:
                confidence = float(row.get("conf", "-1"))
                text = (row.get("text") or "").strip()
                if not text or confidence < 0:
                    continue
                rows.append({
                    "text": text[:200],
                    "confidence": confidence,
                    "left": int(row.get("left", 0)),
                    "top": int(row.get("top", 0)),
                    "width": int(row.get("width", 0)),
                    "height": int(row.get("height", 0)),
                    "page_num": int(row.get("page_num", 1)),
                    "block_num": int(row.get("block_num", 0)),
                })
            except (TypeError, ValueError):
                continue
        payload: dict[str, Any] = {
            "status": "succeeded",
            "tool": "Tesseract OCR",
            "word_count": len(rows),
            "words": rows[:20000],
            "warning": "OCR boxes are visual hypotheses. Do not click a label unless it is unique, high-confidence and corroborated by WinCore or a scenario assertion.",
        }
        (output_dir / "ocr-words.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return {
            "status": "succeeded",
            "tool": "Tesseract OCR",
            "word_count": len(rows),
            "artifact": "ocr-words.json",
            "warning": payload["warning"],
        }
    except subprocess.TimeoutExpired:
        return {"status": "timed_out", "tool": "Tesseract OCR"}
    except OSError as exc:
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
