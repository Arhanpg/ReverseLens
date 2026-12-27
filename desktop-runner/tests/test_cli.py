import json
import shutil
import subprocess
from pathlib import Path

import pytest

from reverselens_desktop import cli

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_cli_validate_registry_succeeds(capsys):
    rc = cli.main(["validate-registry"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "valid"
    assert out["application_count"] == 25
    assert out["profile_count"] == 10


def test_cli_list_all_and_by_category(capsys):
    assert cli.main(["list"]) == 0
    all_data = json.loads(capsys.readouterr().out)
    assert all_data["count"] == 25

    assert cli.main(["list", "--category", "video-editing"]) == 0
    vid = json.loads(capsys.readouterr().out)
    ids = {item["application_id"] for item in vid["applications"]}
    assert {"capcut", "clipchamp", "openshot", "filmora", "premiere-pro", "davinci-resolve", "after-effects", "shotcut", "kdenlive", "blender"} == ids


def test_cli_info_returns_target_and_profile(capsys):
    assert cli.main(["info", "--app", "premiere-pro"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["target"]["installation"]["mode"] == "preinstalled_only"
    assert data["profile"]["profile_id"] == "video-editing"


def test_cli_unknown_app_returns_nonzero(capsys):
    rc = cli.main(["info", "--app", "unknown-app-xyz"])
    assert rc == 2
    assert "Unknown desktop application" in capsys.readouterr().err


def test_cli_run_parses_all_documented_flags():
    parser = cli.build_parser()
    args = parser.parse_args([
        "run", "--app", "capcut", "--keep", "--procmon",
        "--duration", "30", "--preinstalled-only", "--install-if-missing", "--non-interactive",
    ])
    assert args.app == "capcut"
    assert args.keep is True
    assert args.procmon is True
    assert args.duration == 30
    assert args.preinstalled_only is True
    assert args.install_if_missing is True
    assert args.non_interactive is True


def test_powershell_wrapper_syntax():
    ps_script = REPO_ROOT / "scripts" / "desktop-app-lab.ps1"
    ps_exe = shutil.which("powershell.exe") or shutil.which("pwsh")
    if not ps_exe:
        pytest.skip("PowerShell not available")
    cmd = [
        ps_exe, "-NoProfile", "-NonInteractive", "-Command",
        (
            f"$errors = $null; "
            f"[System.Management.Automation.Language.Parser]::ParseFile('{ps_script}', [ref]$null, [ref]$errors) | Out-Null; "
            f"if ($errors -and $errors.Count -gt 0) {{ $errors | ForEach-Object {{ $_.ToString() }}; exit 1 }}"
        ),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stdout + res.stderr


def test_bash_wrapper_syntax():
    sh_script = REPO_ROOT / "scripts" / "desktop-app-lab.sh"
    git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    if git_bash.is_file():
        bash_exe = str(git_bash)
    else:
        bash_exe = shutil.which("bash")
    if not bash_exe:
        pytest.skip("bash not available")
    res = subprocess.run([bash_exe, "-n", str(sh_script)], capture_output=True, text=True, check=False)
    if "execvpe(/bin/bash) failed" in (res.stdout + res.stderr):
        pytest.skip("WSL bash stub has no installed distro")
    assert res.returncode == 0, res.stdout + res.stderr


def test_cli_parses_unattended_auto_test_and_strict_l3():
    parser = cli.build_parser()
    args = parser.parse_args([
        "auto-test",
        "--app", "capcut",
        "--duration", "30",
        "--strict-l3",
        "--webview",
        "--engines", "appium-wincore,winapp-cli,ffprobe",
    ])
    assert args.command == "auto-test"
    assert args.app == "capcut"
    assert args.duration == 30
    assert args.strict_l3 is True
    assert args.webview is True
    assert args.install_if_missing is True
    assert args.engines == "appium-wincore,winapp-cli,ffprobe"


def test_cli_parses_no_install_if_missing():
    parser = cli.build_parser()
    args = parser.parse_args([
        "auto-test", "--app", "premiere-pro",
        "--preinstalled-only", "--no-install-if-missing",
    ])
    assert args.preinstalled_only is True
    assert args.install_if_missing is False


def test_cli_parses_wincore_smoke():
    parser = cli.build_parser()
    args = parser.parse_args(["wincore-smoke", "--process", "notepad"])
    assert args.command == "wincore-smoke"
    assert args.process == "notepad"


def test_cli_parses_source_benchmark_options():
    parser = cli.build_parser()
    args = parser.parse_args([
        "source-benchmark", "--path", "C:/apps/sample",
        "--out", "D:/reports/sample", "--ground-truth", "D:/fixtures/original",
        "--native", "--analysis", "--max-files", "3000", "--max-total-mb", "2048",
    ])
    assert args.command == "source-benchmark"
    assert args.path == "C:/apps/sample"
    assert args.out == "D:/reports/sample"
    assert args.ground_truth == "D:/fixtures/original"
    assert args.native is True
    assert args.analysis is True
    assert args.max_files == 3000
    assert args.max_total_mb == 2048
