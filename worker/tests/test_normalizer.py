from pathlib import Path
import json

from reverselens_worker.normalizer import normalize_engine


def test_androguard_normalizer_emits_hashed_permission_evidence(tmp_path):
    summary = tmp_path / "raw/analysis/androguard-summary.json"
    summary.parent.mkdir(parents=True)
    summary.write_text(json.dumps({
        "package": "org.example.lab",
        "permissions": ["android.permission.INTERNET"],
        "activities": ["org.example.lab.MainActivity"],
        "services": [],
        "receivers": [],
        "providers": [],
        "dex_entries": [{"name": "classes.dex", "size_bytes": 1000}]
    }))
    rows = normalize_engine("androguard", tmp_path)
    keys = {row["canonical_key"] for row in rows}
    assert "package_metadata:org.example.lab" in keys
    assert "permission:android.permission.internet" in keys
    assert all(len(row["evidence_sha256"]) == 64 for row in rows)


def test_apktool_normalizer_extracts_permissions_and_components(tmp_path):
    manifest = tmp_path / "raw/decoded/AndroidManifest.xml"
    manifest.parent.mkdir(parents=True)
    manifest.write_text("""<manifest xmlns:android="http://schemas.android.com/apk/res/android">
      <uses-permission android:name="android.permission.INTERNET" />
      <application><activity android:name="org.example.MainActivity" /></application>
    </manifest>""")
    rows = normalize_engine("apktool", tmp_path)
    keys = {row["canonical_key"] for row in rows}
    assert "permission:android.permission.internet" in keys
    assert "manifest_component:activity:org.example.mainactivity" in keys


def test_jadx_url_strings_strip_userinfo_query_and_fragment(tmp_path):
    source = tmp_path / "raw/decompiled/demo/Api.java"
    source.parent.mkdir(parents=True)
    source.write_text('''
      class Api {
        String endpoint = "https://user:pass@EXAMPLE.com/v1/items?token=secret#frag";
        String password = "not-for-export";
        String label = "visible client label";
      }
    ''')
    rows = normalize_engine("jadx", tmp_path)
    endpoints = [row["observed_value"] for row in rows if row["item_type"] == "endpoint"]
    strings = [row["observed_value"] for row in rows if row["item_type"] == "string_literal"]
    assert "https://example.com/v1/items" in endpoints
    assert all("secret" not in value and "user:pass" not in value for value in endpoints)
    assert "visible client label" in strings
    assert "not-for-export" not in strings


def test_bundletool_normalizer_emits_split_inventory_and_manifest(tmp_path):
    manifest = tmp_path / "raw/manifest.xml"
    manifest.parent.mkdir(parents=True)
    manifest.write_text('''<manifest xmlns:android="http://schemas.android.com/apk/res/android">
      <uses-permission android:name="android.permission.INTERNET" />
    </manifest>''')
    split_file = tmp_path / "raw/split-inventory.json"
    split_file.write_text(json.dumps({"splits":[{"name":"base-master.apk","size_bytes":4096}]}))
    rows = normalize_engine("bundletool", tmp_path)
    keys = {row["canonical_key"] for row in rows}
    assert "permission:android.permission.internet" in keys
    assert "apk_split:base-master.apk" in keys



def test_apkid_normalizer_reads_files_matches_arrays(tmp_path):
    summary = tmp_path / "raw/apkid-summary.json"
    summary.parent.mkdir(parents=True)
    summary.write_text(json.dumps({
        "apkid_version": "3.2.0",
        "files": [{
            "filename": "/tmp/input/demo.apk!classes.dex",
            "matches": {
                "packer": ["DexGuard"],
                "compiler": ["r8"],
                "anti_vm": ["Build.FINGERPRINT check", "Build.MODEL check"],
                "anti_debug": ["Debug.isDebuggerConnected() check"],
                "protector": ["Play Integrity API"],
                "obfuscator": ["unreadable method names"],
                "yara_issue": ["yara issue - dex file recognized"],
            },
        }],
    }))
    rows = normalize_engine("apkid", tmp_path)
    values = {row["observed_value"] for row in rows}
    categories = {row["attributes"]["detection_category"] for row in rows}

    assert "packer: DexGuard" in values
    assert "compiler: r8" in values
    assert "anti_vm: Build.FINGERPRINT check" in values
    assert "anti_debug: Debug.isDebuggerConnected() check" in values
    assert "protector: Play Integrity API" in values
    assert "obfuscator: unreadable method names" in values
    assert "yara_issue: yara issue - dex file recognized" in values
    assert categories == {"packer", "compiler", "anti_vm", "anti_debug", "protector", "obfuscator", "yara_issue"}
    assert all(row["evidence_path"] == "raw/apkid-summary.json" for row in rows)
    assert all(len(row["evidence_sha256"]) == 64 for row in rows)


def test_apkid_normalizer_reads_live_matches_without_json_suffix(tmp_path):
    import reverselens_worker.normalizer as normalizer

    raw_match = tmp_path / "raw/matches/tmp/input/demo.apk"
    raw_match.parent.mkdir(parents=True)
    raw_match.write_text(json.dumps({
        "apkid_version": "3.2.0",
        "files": [{
            "filename": "/tmp/input/demo.apk!classes.dex",
            "matches": {"compiler": ["r8"], "packer": ["DexGuard"]},
        }],
    }))
    rows = normalizer.normalize_engine("apkid", tmp_path)
    assert {row["observed_value"] for row in rows} == {"compiler: r8", "packer: DexGuard"}
    assert all(row["evidence_path"] == "raw/matches/tmp/input/demo.apk" for row in rows)


def test_normalizer_reports_truncation_and_preserves_legacy_interface(tmp_path, monkeypatch):
    import reverselens_worker.normalizer as normalizer

    summary = tmp_path / "raw/apkid-summary.json"
    summary.parent.mkdir(parents=True)
    summary.write_text(json.dumps({
        "files": [{
            "filename": "demo.apk!classes.dex",
            "matches": {"compiler": ["r8", "d8"], "packer": ["DexGuard"]},
        }]
    }))
    monkeypatch.setattr(normalizer, "MAX_OBSERVATIONS", 2)

    rows, metadata = normalizer.normalize_engine_with_metadata("apkid", tmp_path)
    assert len(rows) == 2
    assert metadata["limit"] == 2
    assert metadata["emitted"] == 2
    assert metadata["truncated"] is True
    assert metadata["omitted_count"] is None
    assert metadata["omitted_count_exact"] is False

    legacy_rows = normalizer.normalize_engine("apkid", tmp_path)
    assert isinstance(legacy_rows, list)


def test_apkleaks_normalizer_falls_back_to_stdout_when_results_json_is_empty(tmp_path):
    raw = tmp_path / "raw/apkleaks/results.json"
    raw.parent.mkdir(parents=True)
    raw.write_text("", encoding="utf-8")
    stdout = tmp_path / "logs/command-1.stdout.txt"
    stdout.parent.mkdir(parents=True)
    stdout.write_text(
        "\x1b[92m[Firebase]\x1b[0m\n"
        "- https://demo.firebaseio.com\n"
        "[Generic_API_Key]\n"
        "- ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789\n",
        encoding="utf-8",
    )
    rows = normalize_engine("apkleaks", tmp_path)
    values = [row["observed_value"] for row in rows]
    assert len(rows) == 2
    assert any("demo.firebaseio.com" in v for v in values)
    assert all("ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ" not in v for v in values)
    assert any("REDACTED" in v for v in values)
    assert all(row["attributes"]["source"] == "stdout_fallback" for row in rows)


def test_normalizer_redacts_google_aiza_api_keys(tmp_path):
    fake_key = "AIza" + "SyTestKey1234567890abcdefghijklmnop"
    assert len(fake_key) == 39
    xml_path = tmp_path / "raw/decoded/res/values/strings.xml"
    xml_path.parent.mkdir(parents=True)
    xml_path.write_text(
        f'<resources><string name="google_api_key">{fake_key}</string></resources>',
        encoding="utf-8",
    )
    rows = normalize_engine("apktool", tmp_path)
    values = [row["observed_value"] for row in rows]
    assert all(fake_key not in v for v in values)
    assert any("REDACTED_CANDIDATE" in v for v in values)
