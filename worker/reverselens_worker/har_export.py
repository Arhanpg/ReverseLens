from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from .web_capture import redact_text

def _redact_text(value: str) -> str:
    import re
    value = re.sub(r"(?i)(bearer\\s+)[A-Za-z0-9._~+/-]+=*", r"\\1[REDACTED]", value)
    value = re.sub(r"(?i)((?:api[_-]?key|token|secret|password)=)[^&\\s\\\"'<>]+", r"\\1[REDACTED]", value)
    return re.sub(r"([?&][A-Za-z0-9_.~%+-]+=)[^&#\\\"'\\s<>]+", r"\\1[REDACTED]", value)


SECRET_HEADERS = {
    "authorization", "proxy-authorization", "cookie", "cookie2",
    "set-cookie", "set-cookie2", "x-api-key", "x-auth-token",
    "x-csrf-token", "x-xsrf-token",
}


def _safe_url(value: str) -> str:
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        if not host:
            return ""
        host = host.lower()
        if parsed.port:
            host = f"{host}:{parsed.port}"
        return urlunsplit((parsed.scheme.lower(), host, parsed.path or "/", "", ""))
    except ValueError:
        return ""


def _headers(rows: object) -> list[dict]:
    cleaned = []
    if not isinstance(rows, list):
        return cleaned
    for item in rows:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        name = item["name"][:256]
        value = "[REDACTED]" if name.lower() in SECRET_HEADERS else _redact_text(str(item.get("value", "")))
        cleaned.append({"name": name, "value": value[:4096]})
    return cleaned


def redact_har_document(document: dict) -> dict:
    """Return a conservative HAR 1.2 view without credentials, query values or bodies."""
    if not isinstance(document, dict):
        raise ValueError("HAR document must be a JSON object")
    log = document.get("log")
    if not isinstance(log, dict) or not isinstance(log.get("entries"), list):
        raise ValueError("HAR document has no log.entries array")

    safe_log = {
        "version": str(log.get("version", "1.2"))[:16],
        "creator": log.get("creator") if isinstance(log.get("creator"), dict) else {"name": "ReverseLens", "version": "1"},
        "pages": [],
        "entries": [],
    }
    for page in log.get("pages", []):
        if not isinstance(page, dict):
            continue
        safe_page = {k: v for k, v in page.items() if k not in {"comment"} and not k.startswith("_")}
        safe_page["title"] = _redact_text(str(safe_page.get("title", "")))[:500]
        safe_page["startedDateTime"] = str(safe_page.get("startedDateTime", ""))[:64]
        safe_log["pages"].append(safe_page)

    for entry in log["entries"]:
        if not isinstance(entry, dict):
            continue
        request = entry.get("request") if isinstance(entry.get("request"), dict) else {}
        response = entry.get("response") if isinstance(entry.get("response"), dict) else {}
        safe_request = {k: v for k, v in request.items()
                        if k not in {"cookies", "queryString", "postData", "comment"} and not k.startswith("_")}
        safe_response = {k: v for k, v in response.items()
                         if k not in {"cookies", "comment", "redirectURL"} and not k.startswith("_")}
        safe_request["url"] = _safe_url(str(request.get("url", "")))
        safe_response["redirectURL"] = _safe_url(str(response.get("redirectURL", ""))) if response.get("redirectURL") else ""
        safe_request["headers"] = _headers(request.get("headers"))
        safe_response["headers"] = _headers(response.get("headers"))
        safe_request["cookies"] = []
        safe_response["cookies"] = []
        safe_response["content"] = {
            "size": int((response.get("content") or {}).get("size", 0) or 0),
            "mimeType": str((response.get("content") or {}).get("mimeType", ""))[:256],
        }
        safe_entry = {k: v for k, v in entry.items()
                      if k not in {"comment", "serverIPAddress", "connection"} and not k.startswith("_")}
        safe_entry["request"] = safe_request
        safe_entry["response"] = safe_response
        safe_entry["pageref"] = str(entry.get("pageref", ""))[:128]
        safe_log["entries"].append(safe_entry)
    return {"log": safe_log}


def redact_har_file(source: Path, destination: Path) -> dict:
    document = json.loads(source.read_text(encoding="utf-8"))
    safe = redact_har_document(document)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(safe, indent=2, sort_keys=True), encoding="utf-8")
    return {"path": destination.name, "entries": len(safe["log"]["entries"]),
            "size_bytes": destination.stat().st_size}
