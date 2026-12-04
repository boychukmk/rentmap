import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="start.bat is the Windows launcher")

ROOT = Path(__file__).parent.parent


def test_start_bat_skips_a_python_that_does_not_run(tmp_path):
    """On Windows 10/11, python.exe in %LOCALAPPDATA%\\Microsoft\\WindowsApps is a Microsoft Store stub: it is found on
    PATH even when Python is not installed (and can hide a real one), and every call to it fails. The launcher must
    not trust PATH alone: it has to skip it and print its own "Python 3.9 or newer is required" message."""
    fake = tmp_path / "bin"
    fake.mkdir()
    system = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    shutil.copy(system / "System32" / "find.exe", fake / "python.exe")   # on PATH, but fails on every call, like the stub
    env = dict(os.environ, PATH=os.pathsep.join([str(fake), str(system / "System32"), str(system)]))

    r = subprocess.run(["cmd", "/c", str(ROOT / "start.bat")], env=env, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, errors="replace", timeout=60)

    assert "Python 3.9 or newer is required" in r.stdout, r.stdout + r.stderr
    assert r.returncode != 0
    assert not (ROOT / ".venv").exists()
