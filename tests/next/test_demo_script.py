"""scripts/demo.py has no default third-party endpoint (R7.4; ADR 0003, ADR 0022).

The script runs over ``psychtool_next`` (retargeted in casemoor-rename task 3.3; it
used the removed legacy package before). It runs in a
subprocess with a scrubbed environment. A ``sitecustomize`` module injected on
``PYTHONPATH`` makes any socket connection or DNS lookup raise and leave a
marker file, so the tests prove that nothing tried to reach a network.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "scripts" / "demo.py"
_URL = re.compile(r"https?://[^\s\"')>]+")
_LOCAL_URL = re.compile(r"^https?://(localhost|127\.\d+\.\d+\.\d+|\[::1\])([:/]|$)")

_GUARD = """
import socket
from pathlib import Path

_MARK = Path(__file__).with_name("network_attempt.txt")


def _blocked(*args, **kwargs):
    _MARK.write_text("attempt", encoding="utf-8")
    raise OSError("network disabled in test")


socket.socket.connect = _blocked
socket.socket.connect_ex = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked
"""


def _run(tmp_path: Path, extra_env: dict[str, str], *args: str) -> tuple[int, str, bool]:
    guard = tmp_path / "guard"
    guard.mkdir()
    (guard / "sitecustomize.py").write_text(_GUARD, encoding="utf-8")
    env = {
        key: os.environ[key]
        for key in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE")
        if key in os.environ
    }
    env["PYTHONPATH"] = os.pathsep.join([str(guard), str(ROOT)])
    env["PYTHONIOENCODING"] = "utf-8"
    env.update(extra_env)
    result = subprocess.run(  # noqa: S603
        [sys.executable, str(DEMO), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        cwd=tmp_path,
        timeout=120,
        check=False,
    )
    return result.returncode, result.stdout + result.stderr, (guard / "network_attempt.txt").exists()


def test_source_names_no_remote_url() -> None:
    urls = _URL.findall(DEMO.read_text(encoding="utf-8"))
    assert urls == [u for u in urls if _LOCAL_URL.match(u)]


def test_source_does_not_default_the_base_url() -> None:
    text = DEMO.read_text(encoding="utf-8")
    assert 'os.environ.get("PSYCHTOOL_BASE_URL", "")' in text


def test_without_a_base_url_nothing_is_sent_even_with_key_and_approval(tmp_path: Path) -> None:
    code, out, attempted = _run(
        tmp_path,
        {"PSYCHTOOL_API_KEY": "synthetic-test-key"},
        "--synthetic-auto",
        "--approval-reason",
        "synthetic fixture",
    )
    assert code == 1
    assert not attempted
    assert "synthetic-test-key" not in out
    assert "PSYCHTOOL_BASE_URL" in out
    assert "4. 模型起草" not in out


def test_a_remote_base_url_is_refused_without_a_connection(tmp_path: Path) -> None:
    code, out, attempted = _run(
        tmp_path,
        {"PSYCHTOOL_API_KEY": "synthetic-test-key", "PSYCHTOOL_BASE_URL": "https://example.com/v1"},
        "--synthetic-auto",
        "--approval-reason",
        "synthetic fixture",
    )
    assert code == 1
    assert not attempted
    assert "example.com" not in out
    assert "synthetic-test-key" not in out


@pytest.mark.parametrize("args", [[], ["--synthetic-auto"]])
def test_without_key_or_approval_it_skips_the_model_step_and_exits_cleanly(
    tmp_path: Path, args: list[str]
) -> None:
    code, out, attempted = _run(tmp_path, {}, *args)
    assert code == 0
    assert not attempted
    assert "跳过" in out
    assert "完成" in out


def test_with_a_key_but_no_approval_it_does_not_report_a_missing_key(tmp_path: Path) -> None:
    code, out, attempted = _run(tmp_path, {"PSYCHTOOL_API_KEY": "synthetic-test-key"})
    assert code == 0
    assert not attempted
    assert "--synthetic-auto" in out
    assert "未设置 PSYCHTOOL_API_KEY" not in out
    assert "synthetic-test-key" not in out
