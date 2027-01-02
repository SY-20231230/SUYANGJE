"""stop.ps1 against real, harmless processes in a private folder. Nothing it did not start may be touched."""

import json
import os
import subprocess
import sys
import time

import pytest

from suyangje.main import ROOT

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell script")
SLEEP = f'"{sys.executable}" -c "import time; time.sleep(60)"'
REAL = "$env:SystemRoot\\System32\\taskkill.exe"


def powershell(*args):
    return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)


def started(pid):
    return int(powershell("-Command", f"(Get-Process -Id {pid}).StartTime.ToFileTimeUtc()").stdout)


@pytest.fixture
def part():
    """The way start.ps1 does it: a cmd that owns the real server."""
    opened = []

    def start(name):
        p = subprocess.Popen(f'{os.environ["ComSpec"]} /d /s /c "{SLEEP}"', creationflags=subprocess.CREATE_NO_WINDOW)
        opened.append(p)
        time.sleep(0.5)
        return p, {"name": name, "id": p.pid, "started": started(p.pid)}

    yield start
    for p in opened:
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)


@pytest.fixture
def stop(tmp_path):
    def run(parts, taskkill=None):
        text = (ROOT / "stop.ps1").read_text("utf-8-sig")
        if taskkill:
            fake = tmp_path / "fake.cmd"
            fake.write_text(taskkill, "ascii")
            assert text.count(REAL) == 1
            text = text.replace(REAL, str(fake))
        (tmp_path / "stop.ps1").write_text(text, "utf-8-sig")
        (tmp_path / "runtime").mkdir(exist_ok=True)
        record = tmp_path / "runtime/processes.json"
        record.write_text(json.dumps(parts), "utf-8")
        return powershell("-File", str(tmp_path / "stop.ps1")), record
    return run


def test_both_parts_are_stopped(part, stop):
    (a, back), (b, front) = part("backend"), part("frontend")
    done, record = stop([back, front])
    assert done.returncode == 0 and a.wait(5) is not None and b.wait(5) is not None and not record.exists()


def test_a_backend_that_already_ended_does_not_leave_the_frontend(part, stop):
    (a, back), (b, front) = part("backend"), part("frontend")
    subprocess.run(["taskkill", "/PID", str(a.pid), "/T", "/F"], capture_output=True)
    a.wait(5)
    done, record = stop([back, front])
    assert done.returncode == 0 and b.wait(5) is not None and not record.exists()


def test_a_taskkill_error_is_ignored_when_everything_is_gone(part, stop):
    """The child ended between listing and killing: taskkill kills the tree but reports 128."""
    (a, back), (b, front) = part("backend"), part("frontend")
    done, record = stop([back, front], "@taskkill.exe %* >nul 2>&1\n@echo ERROR: not supported 1>&2\n@exit /b 128\n")
    assert done.returncode == 0 and a.wait(5) is not None and b.wait(5) is not None and not record.exists()


def test_a_process_that_really_stays_is_reported_after_the_others(part, stop):
    (a, back), (b, front) = part("backend"), part("frontend")
    done, record = stop([back, front], f'@if "%2"=="{back["id"]}" exit /b 0\n@taskkill.exe %*\n')
    assert done.returncode != 0 and str(back["id"]) in done.stdout + done.stderr
    assert a.poll() is None and b.wait(5) is not None and record.exists()  # kept, so stopping can be tried again


def test_another_process_with_the_same_number_is_left_alone(part, stop):
    a, back = part("backend")
    done, _ = stop([{**back, "started": back["started"] - 1}])
    assert done.returncode == 0 and a.poll() is None
