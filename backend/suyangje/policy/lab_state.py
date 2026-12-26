"""Read-only view of the local Docker lab.

Only the three fixed queries in `_query` can run. No caller supplies a command, a
container name or a flag: the only variable parts are IDs that Docker itself returned.
"""

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

from ..domain.ids import digest

ROOT = Path(__file__).resolve().parents[3]
PROJECT_LABEL = "com.docker.compose.project=suyangje-lab"
QUERY_TIMEOUT_S = 10
SERVICES = {"LAB-JUICE": ("juice", 8101), "LAB-CONTROL-A": ("control-a", 8102), "LAB-CONTROL-B": ("control-b", 8103)}
GATEWAY = "gateway"
_PYTHON = "python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76"
# The images pinned in lab/compose.yaml. A test keeps the two in step.
IMAGES = {
    "juice": "bkimminich/juice-shop:v20.5.0@sha256:c9fee339f833aafdcd7da115c9b99409f2766de5e2882f0267838efafbfedd09",
    "control-a": _PYTHON, "control-b": _PYTHON, GATEWAY: _PYTHON,
}
_CODE = {"control-a": "control_app/app.py", "control-b": "control_app/app.py", GATEWAY: "gateway/gateway.py"}
_QUERIES = {
    "list": ("ps", "-q", "--no-trunc", "--filter", "label=" + PROJECT_LABEL),
    "containers": ("container", "inspect"),
    "networks": ("network", "inspect"),
}
_ID = re.compile(r"[0-9a-f]{64}")


class LabUnavailable(Exception):
    """Docker could not be read, so nothing about the lab is known."""


def _query(name: str, ids: tuple[str, ...] = ()) -> str:
    if (name == "list") == bool(ids) or not all(_ID.fullmatch(i) for i in ids):
        raise LabUnavailable("허용되지 않은 조회")
    exe = shutil.which("docker")
    if exe is None:
        raise LabUnavailable("Docker를 찾을 수 없음")
    try:
        done = subprocess.run([exe, *_QUERIES[name], *ids], capture_output=True, stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                              timeout=QUERY_TIMEOUT_S, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise LabUnavailable("Docker가 응답하지 않음") from None
    if done.returncode:
        raise LabUnavailable("Docker 조회 실패")
    return done.stdout


def _bindings(box: dict) -> list[tuple[str, str]]:
    ports = box["NetworkSettings"]["Ports"] or {}
    return sorted((b["HostIp"], b["HostPort"]) for entry in ports.values() for b in entry or [])


def _problems(service: str, box: dict, networks: dict[str, dict]) -> list[str]:
    host, out = box["HostConfig"], []
    if box["State"]["Status"] != "running":
        out.append("실행 중이 아님")
    if box["Config"]["Image"] != IMAGES[service]:
        out.append("고정한 이미지와 다름")
    if host["Privileged"] or host["CapAdd"] or host["NetworkMode"] == "host" or host["PidMode"] == "host":
        out.append("권한 또는 네임스페이스가 격리되지 않음")
    if any(m["RW"] or "docker.sock" in m["Source"] for m in box["Mounts"]):
        out.append("쓰기 가능 마운트 또는 Docker 소켓")
    if service == GATEWAY:
        if _bindings(box) != sorted(("127.0.0.1", str(port)) for _, port in SERVICES.values()):
            out.append("127.0.0.1의 고정 포트가 아닌 바인딩")
    else:
        joined = [networks[n["NetworkID"]] for n in box["NetworkSettings"]["Networks"].values()]
        if not joined or not all(n["Internal"] for n in joined):
            out.append("외부 경로가 있는 네트워크에 연결됨")
        if _bindings(box):
            out.append("호스트 포트가 직접 공개됨")
    return [f"{service}: {p}" for p in out]


def _facts(service: str, box: dict, networks: dict[str, dict]) -> dict:
    """Everything whose change must void an earlier check. Only its hash leaves this module."""
    config, host = box["Config"], box["HostConfig"]
    code = _CODE.get(service)
    return {
        "id": box["Id"], "image": [config["Image"], box["Image"]], "started": box["State"]["StartedAt"],
        "run": [config["Cmd"], config["Entrypoint"], config["User"], config["Env"]],
        "host": [host[k] for k in ("Privileged", "CapAdd", "CapDrop", "SecurityOpt", "ReadonlyRootfs", "NetworkMode", "PidMode", "ExtraHosts")],
        "mounts": sorted([m["Source"], m["Destination"], m["RW"]] for m in box["Mounts"]),
        "ports": _bindings(box),
        "networks": sorted([n["NetworkID"], networks[n["NetworkID"]]["Internal"]] for n in box["NetworkSettings"]["Networks"].values()),
        "code": hashlib.sha256((ROOT / "lab" / code).read_bytes()).hexdigest() if code else None,
    }


def evaluate(boxes: list[dict], networks: dict[str, dict]) -> dict[str, dict]:
    """Per target: isolation problems and a fingerprint of the exact configuration."""
    found: dict[str, dict] = {}
    shared: list[str] = []
    for box in boxes:
        service = box["Config"]["Labels"].get("com.docker.compose.service", "?")
        if service not in IMAGES or service in found:
            shared.append(f"{service[:40]}: 예상하지 않은 랩 컨테이너")
        else:
            found[service] = box
    known = {b["Id"] for b in found.values()}
    if any(n["Internal"] and not set(n.get("Containers") or {}) <= known for n in networks.values()):
        shared.append("격리 네트워크에 다른 컨테이너가 연결됨")
    shared += _problems(GATEWAY, found[GATEWAY], networks) if GATEWAY in found else [f"{GATEWAY}: 실행 중이 아님"]
    out = {}
    for target, (service, _) in SERVICES.items():
        box = found.get(service)
        problems = shared + (_problems(service, box, networks) if box else [f"{service}: 실행 중이 아님"])
        complete = box is not None and GATEWAY in found
        out[target] = {
            "isolated": not problems, "problems": problems, "image": box["Config"]["Image"] if box else None,
            "fingerprint": digest([_facts(s, found[s], networks) for s in (service, GATEWAY)]) if complete else None,
        }
    return out


def inspect_lab() -> dict[str, dict]:
    ids = tuple(_query("list").split())
    if not ids:
        return evaluate([], {})
    try:
        boxes = json.loads(_query("containers", ids))
        used = {n["NetworkID"] for b in boxes for n in b["NetworkSettings"]["Networks"].values()}
        networks = {n["Id"]: n for n in json.loads(_query("networks", tuple(sorted(used))))} if used else {}
        return evaluate(boxes, networks)
    except (KeyError, TypeError, ValueError, OSError):
        raise LabUnavailable("Docker 응답을 해석할 수 없음") from None
