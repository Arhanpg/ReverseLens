import pytest

from reverselens_worker.web_capture import CaptureCancelled, capture_web
from reverselens_worker.web_worker import make_cancellation_check


def test_capture_stops_before_playwright_launch_when_already_cancelled(tmp_path):
    with pytest.raises(CaptureCancelled, match="cancelled"):
        capture_web({}, tmp_path, cancellation_check=lambda: True)


def test_cancellation_poll_is_throttled_and_remembers_latest_state(monkeypatch):
    import reverselens_worker.web_worker as worker

    states = iter([
        {"cancelled": False, "status": "running"},
        {"cancelled": True, "status": "cancel_requested"},
    ])
    calls = []

    def fake_control(api_url, token, run_id):
        calls.append((api_url, token, run_id))
        return next(states)

    times = iter([10.0, 10.5, 11.1])
    monkeypatch.setattr(worker, "heartbeat_state", fake_control)
    monkeypatch.setattr(worker.time, "monotonic", lambda: next(times))

    should_cancel = make_cancellation_check("http://api:8080", "secret", "run-1", 1.0)
    assert should_cancel() is False
    # The second check falls inside the poll interval and uses the last state.
    assert should_cancel() is False
    # Once the interval expires, the updated server state is observed.
    assert should_cancel() is True
    assert calls == [
        ("http://api:8080", "secret", "run-1"),
        ("http://api:8080", "secret", "run-1"),
    ]


def test_control_state_rejects_invalid_payload(monkeypatch):
    import reverselens_worker.web_worker as worker

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"status": "running"}

    monkeypatch.setattr(worker.requests, "get", lambda *args, **kwargs: Response())
    with pytest.raises(RuntimeError, match="invalid response"):
        worker.control_state("http://api:8080", "secret", "run-1")



def test_cancellation_during_navigation_still_scrubs_and_deletes_raw_har(tmp_path, monkeypatch):
    import json
    import sys
    import types
    from datetime import datetime, timedelta, timezone
    from pathlib import Path
    from types import SimpleNamespace

    class FakePage:
        def route(self, pattern, handler):
            self.route_handler = handler

        def set_default_timeout(self, value):
            return None

        def on(self, event, handler):
            return None

        def goto(self, url, wait_until, timeout):
            return SimpleNamespace(status=200)

    class FakeContext:
        def __init__(self, options):
            self.options = options

        def new_page(self):
            return FakePage()

        def close(self):
            raw_path = Path(self.options["record_har_path"])
            raw_path.parent.mkdir(parents=True, exist_ok=True)
            raw_path.write_text(json.dumps({
                "log": {"version": "1.2", "creator": {"name": "fixture", "version": "1"},
                        "pages": [], "entries": []}
            }), encoding="utf-8")

    class FakeBrowser:
        def new_context(self, **options):
            self.context = FakeContext(options)
            return self.context

        def close(self):
            return None

    class FakeChromium:
        def launch(self, **kwargs):
            return FakeBrowser()

    class FakePlaywrightManager:
        def __enter__(self):
            return SimpleNamespace(chromium=FakeChromium())

        def __exit__(self, exc_type, exc, traceback):
            return False

    playwright_package = types.ModuleType("playwright")
    playwright_sync = types.ModuleType("playwright.sync_api")
    playwright_sync.sync_playwright = FakePlaywrightManager
    playwright_package.sync_api = playwright_sync
    monkeypatch.setitem(sys.modules, "playwright", playwright_package)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", playwright_sync)

    controls = iter([False, False, False, True])
    result = capture_web(
        {
            "url": "http://127.0.0.1:3000/",
            "targetId": "local-fixture",
            "runId": "cancelled-run",
            "authorizationExpiresAt": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
            "scope": {
                "allowed_hosts": ["127.0.0.1"],
                "allowed_ports": [3000],
                "allowed_path_prefixes": ["/"],
                "max_requests": 10,
                "max_pages": 2,
                "max_response_bytes": 100_000,
                "max_duration_seconds": 30,
                "local_lab": True,
                "export_har": True,
                "run_analyzers": True,
            },
        },
        tmp_path,
        cancellation_check=lambda: next(controls),
    )

    engine = tmp_path / "web" / "local-fixture" / "run-cancelled-run" / "engines" / "playwright"
    raw_har = engine / "logs" / "capture-raw.har"
    redacted_har = engine / "logs" / "redacted-capture.har"
    assert result["status"] == "cancelled"
    assert result["manifest"]["har_exported"] is True
    assert redacted_har.is_file()
    assert not raw_har.exists(), "Raw HAR must be removed after cancellation cleanup."
    assert not (engine / "analysis" / "analysis-manifest.json").exists(), (
        "Offline analyzers must not start after a capture is cancelled."
    )



def test_heartbeat_state_uses_token_protected_post_and_validates_payload(monkeypatch):
    import reverselens_worker.web_worker as worker

    observed = {}

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"cancelled": False, "status": "running", "reason": None}

    def fake_post(url, **kwargs):
        observed["url"] = url
        observed.update(kwargs)
        return Response()

    monkeypatch.setattr(worker.requests, "post", fake_post)
    state = worker.heartbeat_state("http://api:8080", "worker-secret", "run-2")
    assert state["cancelled"] is False
    assert observed["url"] == "http://api:8080/internal/v1/web-captures/run-2/heartbeat"
    assert observed["headers"] == {"X-ReverseLens-Worker-Token": "worker-secret"}
    assert observed["timeout"] == 5
