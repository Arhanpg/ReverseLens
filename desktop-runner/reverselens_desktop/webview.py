"""Optional Playwright probe for app-owned Chromium/WebView2 CDP endpoints."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
import json


def playwright_capture(output_dir: Path, cdp_url: str | None = None) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    endpoint = cdp_url or os.getenv("REVERSE_LENS_CDP_URL")
    if not endpoint:
        return {"status": "not_configured", "reason": "REVERSE_LENS_CDP_URL_not_set"}
    parsed = urlparse(endpoint)
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        return {"status": "blocked", "reason": "CDP_endpoint_must_be_loopback"}
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"status": "unavailable", "reason": "playwright_python_package_not_installed"}

    pages: list[dict[str, Any]] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp(endpoint, timeout=10_000)
            try:
                for context_index, context in enumerate(browser.contexts):
                    for page_index, page in enumerate(context.pages):
                        item: dict[str, Any] = {
                            "context_index": context_index,
                            "page_index": page_index,
                            "url": page.url[:1000],
                            "title": page.title()[:300],
                            "closed": page.is_closed(),
                        }
                        try:
                            item["dom_stats"] = page.locator("body").evaluate(
                                "(node) => ({tag: node.tagName, elementCount: node.querySelectorAll('*').length})"
                            )
                            screenshot = output_dir / f"webview-{context_index}-{page_index}.png"
                            page.screenshot(path=str(screenshot), full_page=False, timeout=10_000)
                            item["screenshot"] = screenshot.name
                        except Exception as exc:
                            item["capture_error"] = f"{type(exc).__name__}: {exc}"
                        pages.append(item)
            finally:
                # Disconnect only; do not close app-owned browser contexts or pages.
                browser.close()
        (output_dir / "webview-pages.json").write_text(json.dumps(pages, indent=2), encoding="utf-8")
        return {
            "status": "succeeded" if pages else "partial",
            "tool": "Playwright CDP",
            "page_count": len(pages),
            "artifact": "webview-pages.json",
            "note": "DOM structure and screenshots only. This probe does not submit forms, upload files or interact with web content.",
        }
    except Exception as exc:
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
