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
    monkeypatch.setattr(worker, "control_state", fake_control)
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
