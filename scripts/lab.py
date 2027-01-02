"""Manage and verify the local Docker lab: up | verify | status | down.

`verify` inspects containers and networks. It never contacts an outside host.
A passing check writes runtime/lab_isolation.json, valid for four hours, which the
backend compares with the live lab before it sends any request.
"""

import argparse
import json
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from suyangje.policy.lab_state import LabUnavailable, inspect_lab

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ["docker", "compose", "-f", str(ROOT / "lab" / "compose.yaml")]
CONTROL_APPS = ("control-a", "control-b")
ATTESTATION = ROOT / "runtime" / "lab_isolation.json"
VALID_FOR = timedelta(hours=4)


def verify() -> bool:
    ATTESTATION.unlink(missing_ok=True)  # an interrupted check must not leave an old result valid
    try:
        found = inspect_lab()
    except LabUnavailable as exc:
        raise SystemExit(f"랩을 확인하지 못했습니다: {exc}") from None
    now = datetime.now(UTC)
    for target, entry in found.items():
        print(f"{'OK  ' if entry['isolated'] else 'FAIL'} {target}" + "".join(f"\n     - {p}" for p in entry["problems"]))
    report = {"verified_at": now.isoformat(), "expires_at": (now + VALID_FOR).isoformat(), "targets": found}
    ATTESTATION.parent.mkdir(exist_ok=True)
    ATTESTATION.write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
    return all(entry["isolated"] for entry in found.values())


def wait_until_listening() -> None:
    """Poll from inside the lab network so a slow Juice Shop start is not a finding."""
    code = ("import socket\nfor h,p in (('juice',3000),('control-a',8080),('control-b',8080)):\n"
            "  socket.create_connection((h,p),2).close()")
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if subprocess.run([*COMPOSE, "exec", "-T", "gateway", "python", "-c", code], capture_output=True, timeout=30).returncode == 0:
            return
        time.sleep(2)
    raise SystemExit("랩 서비스가 90초 안에 준비되지 않았습니다.")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("up", "verify", "status", "down"))
    command = parser.parse_args().command
    if command == "down":
        ATTESTATION.unlink(missing_ok=True)
        return subprocess.run([*COMPOSE, "down"]).returncode
    if command == "status":
        return subprocess.run([*COMPOSE, "ps"]).returncode
    if command == "up":
        # The app file is mounted, so Compose sees no change when it is edited and would leave the old code running.
        if subprocess.run([*COMPOSE, "up", "-d"]).returncode or subprocess.run([*COMPOSE, "up", "-d", "--no-deps", "--force-recreate", *CONTROL_APPS]).returncode:
            return 1
        wait_until_listening()
    return 0 if verify() else 1


if __name__ == "__main__":
    raise SystemExit(main())
