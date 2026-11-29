import json
from pathlib import Path

from reverselens_worker.har_export import redact_har_document, redact_har_file


def sample_har():
    return {"log": {
        "version": "1.2", "creator": {"name": "test", "version": "1"},
        "pages": [{"startedDateTime": "2026-01-01T00:00:00Z", "id": "p1",
                   "title": "Test", "url": "https://user:pass@example.com/app?session=secret",
                   "pageTimings": {"onContentLoad": 1}}],
        "entries": [{
            "startedDateTime": "2026-01-01T00:00:00Z", "time": 2, "pageref": "p1",
            "request": {
                "method": "GET", "url": "https://user:pass@example.com/app?token=secret",
                "headers": [{"name": "Authorization", "value": "Bearer topsecret"},
                            {"name": "Accept", "value": "text/html"}],
                "cookies": [{"name": "session", "value": "cookie-secret"}],
                "queryString": [{"name": "token", "value": "secret"}],
                "postData": {"text": "password=hunter2"},
            },
            "response": {
                "status": 200, "statusText": "ok", "headers": [{"name": "Set-Cookie", "value": "session=secret"}],
                "cookies": [{"name": "session", "value": "response-cookie"}],
                "content": {"size": 12, "mimeType": "text/html", "text": "response-body-secret"},
                "redirectURL": "https://example.com/next?access_token=secret",
            },
            "serverIPAddress": "10.0.0.1", "_private": "do-not-copy",
        }]
    }}


def test_har_redacts_secrets_cookies_query_headers_and_bodies():
    safe = redact_har_document(sample_har())
    rendered = json.dumps(safe)
    for secret in ("topsecret", "cookie-secret", "response-cookie", "hunter2",
                   "response-body-secret", "access_token=secret", "user:pass",
                   "10.0.0.1", "session=secret", "queryString"):
        assert secret not in rendered
    entry = safe["log"]["entries"][0]
    assert entry["request"]["url"] == "https://example.com/app"
    assert safe["log"]["pages"][0]["url"] == "https://example.com/app"
    assert entry["request"]["headers"] == []
    assert entry["response"]["headers"] == []
    assert entry["request"]["cookies"] == []
    assert "postData" not in entry["request"]
    assert "queryString" not in entry["request"]
    assert "text" not in entry["response"]["content"]
    assert entry["response"]["cookies"] == []
    assert safe["log"]["creator"]["name"] == "ReverseLens"


def test_har_file_writes_only_redacted_document(tmp_path: Path):
    source, destination = tmp_path / "raw.har", tmp_path / "redacted.har"
    source.write_text(json.dumps(sample_har()))
    result = redact_har_file(source, destination)
    assert result["entries"] == 1
    assert destination.is_file()
    assert "topsecret" not in destination.read_text()
