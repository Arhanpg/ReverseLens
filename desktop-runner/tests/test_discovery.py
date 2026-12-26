import types
import psutil

from reverselens_desktop import discovery


class _FakeProc:
    def __init__(self, pid, ppid, name, exe=None, children=None, raise_on_children=None):
        self.pid = pid
        self.info = {
            "pid": pid,
            "ppid": ppid,
            "name": name,
            "exe": exe or f"C:/Apps/{name}",
            "create_time": 1700000000.0,
            "memory_info": types.SimpleNamespace(rss=12345),
        }
        self._children = children or []
        self._raise_on_children = raise_on_children

    def children(self, recursive=True):
        if self._raise_on_children:
            raise self._raise_on_children
        return self._children

    def as_dict(self, attrs=None):
        return dict(self.info)


def test_matches_primary_secondary_and_avoids_similar_names(monkeypatch):
    p_main = _FakeProc(100, 1, "CapCut.exe", "C:/Apps/CapCut/CapCut.exe")
    p_helper = _FakeProc(101, 100, "CapCutHelper.exe", "C:/Apps/CapCut/CapCutHelper.exe")
    p_unrelated = _FakeProc(200, 1, "CapCutInstaller.exe", "C:/Temp/CapCutInstaller.exe")
    p_child = _FakeProc(102, 100, "subproc.exe", "C:/Apps/CapCut/subproc.exe")

    monkeypatch.setattr(psutil, "process_iter", lambda attrs: [p_main, p_helper, p_unrelated])
    monkeypatch.setattr(psutil, "Process", lambda pid: _FakeProc(pid, 1, "CapCut.exe", children=[p_child]))

    res = discovery.discover_processes(["CapCut"], ["CapCutHelper"])
    assert res["status"] == "matched"
    assert [p["pid"] for p in res["primary_matches"]] == [100]
    assert [p["pid"] for p in res["secondary_matches"]] == [101]
    assert [p["pid"] for p in res["tree"]] == [102]
    assert 200 not in {p["pid"] for p in res["processes"]}


def test_detects_ambiguous_multiple_primary_roots(monkeypatch):
    p1 = _FakeProc(10, 1, "gimp-2.10.exe")
    p2 = _FakeProc(20, 1, "gimp-3.0.exe")
    monkeypatch.setattr(psutil, "process_iter", lambda attrs: [p1, p2])
    monkeypatch.setattr(psutil, "Process", lambda pid: _FakeProc(pid, 1, "gimp", children=[]))

    res = discovery.discover_processes(["gimp-2.10", "gimp-3.0"])
    assert res["status"] == "ambiguous"
    assert set(res["ambiguous_roots"]) == {"gimp-2.10", "gimp-3.0"}


def test_handles_access_denied_safely(monkeypatch):
    class _DeniedProc:
        pid = 999

        @property
        def info(self):
            raise psutil.AccessDenied(999)

    monkeypatch.setattr(psutil, "process_iter", lambda attrs: [_DeniedProc()])
    res = discovery.discover_processes(["CapCut"])
    assert res["status"] == "not_found"
    assert len(res["errors"]) == 1
    assert "AccessDenied" in res["errors"][0]["error"]


def test_wait_for_target_processes_handles_delayed_start(monkeypatch):
    calls = {"n": 0}

    def fake_discover(primary, secondary=None):
        calls["n"] += 1
        if calls["n"] < 3:
            return {"status": "not_found", "primary_matches": [], "secondary_matches": [], "tree": [], "processes": [], "ambiguous_roots": [], "errors": []}
        return {"status": "matched", "primary_matches": [{"pid": 77}], "secondary_matches": [], "tree": [], "processes": [{"pid": 77}], "ambiguous_roots": [], "errors": []}

    monkeypatch.setattr(discovery, "discover_processes", fake_discover)
    res = discovery.wait_for_target_processes(["blender"], timeout_seconds=5, poll_interval=0.1)
    assert res["status"] == "matched"
    assert calls["n"] == 3
