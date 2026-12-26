"""The live lab check: fixed read-only queries, and every relevant change is noticed."""

import copy
import json
import subprocess

import pytest

from suyangje.main import ROOT
from suyangje.policy import lab_state
from suyangje.policy.lab_state import GATEWAY, IMAGES, LabUnavailable, evaluate, inspect_lab

INNER, EDGE = "a" * 64, "b" * 64
IDS = {s: str(n) * 64 for n, s in enumerate(IMAGES, 1)}


def box(service):
    gateway = service == GATEWAY
    return {
        "Id": IDS[service], "Image": "sha256:x", "State": {"Status": "running", "StartedAt": "t0"},
        "Config": {"Image": IMAGES[service], "Labels": {"com.docker.compose.service": service}, "Cmd": ["python"], "Entrypoint": None, "User": "65534", "Env": ["LAB_PROFILE=A"]},
        "HostConfig": {"Privileged": False, "CapAdd": None, "CapDrop": ["ALL"], "SecurityOpt": [], "ReadonlyRootfs": True, "NetworkMode": "lab", "PidMode": "", "ExtraHosts": None},
        "Mounts": [{"Source": "app.py", "Destination": "/app/app.py", "RW": False}],
        "NetworkSettings": {"Networks": {"in": {"NetworkID": INNER}, **({"edge": {"NetworkID": EDGE}} if gateway else {})},
                            "Ports": {f"{p}/tcp": [{"HostIp": "127.0.0.1", "HostPort": str(p)}] for p in (8101, 8102, 8103)} if gateway else {}},
    }


def lab():
    return [box(s) for s in IMAGES], {INNER: {"Id": INNER, "Internal": True, "Containers": dict.fromkeys(IDS.values(), {})}, EDGE: {"Id": EDGE, "Internal": False}}


def find(boxes, service):
    return next(b for b in boxes if b["Id"] == IDS[service])


def test_pinned_images_match_the_compose_file():
    text = (ROOT / "lab" / "compose.yaml").read_text("utf-8")
    assert all(f"image: {image}\n" in text for image in IMAGES.values())


def test_healthy_lab_is_isolated_and_stable():
    first = evaluate(*lab())
    assert all(t["isolated"] and t["fingerprint"] for t in first.values()) and evaluate(*lab()) == first
    assert len({t["fingerprint"] for t in first.values()}) == 3


CHANGES = {
    "restarted": lambda b, n: find(b, "control-a")["State"].update(StartedAt="t1"),
    "recreated": lambda b, n: (find(b, "control-a").update(Id="9" * 64), n[INNER]["Containers"].update({"9" * 64: {}})),
    "environment": lambda b, n: find(b, "control-a")["Config"].update(Env=["LAB_PROFILE=B"]),
    "command": lambda b, n: find(b, "control-a")["Config"].update(Cmd=["sh"]),
    "extra host": lambda b, n: find(b, "control-a")["HostConfig"].update(ExtraHosts=["x:1.2.3.4"]),
    "gateway restarted": lambda b, n: find(b, GATEWAY)["State"].update(StartedAt="t1"),
}
BREAKS = {
    "stopped": lambda b, n: find(b, "control-a")["State"].update(Status="exited"),
    "missing": lambda b, n: b.remove(find(b, "control-a")),
    "other image": lambda b, n: find(b, "control-a")["Config"].update(Image="python:latest"),
    "privileged": lambda b, n: find(b, "control-a")["HostConfig"].update(Privileged=True),
    "capability": lambda b, n: find(b, "control-a")["HostConfig"].update(CapAdd=["NET_ADMIN"]),
    "writable mount": lambda b, n: find(b, "control-a")["Mounts"][0].update(RW=True),
    "open network": lambda b, n: n[INNER].update(Internal=False),
    "second network": lambda b, n: find(b, "control-a")["NetworkSettings"]["Networks"].update(x={"NetworkID": EDGE}),
    "own port": lambda b, n: find(b, "control-a")["NetworkSettings"].update(Ports={"80/tcp": [{"HostIp": "0.0.0.0", "HostPort": "80"}]}),
    "gateway on LAN": lambda b, n: find(b, GATEWAY)["NetworkSettings"]["Ports"]["8102/tcp"][0].update(HostIp="0.0.0.0"),
    "gateway missing": lambda b, n: b.remove(find(b, GATEWAY)),
    "stranger on the network": lambda b, n: n[INNER]["Containers"].update({"9" * 64: {}}),
    "duplicate service": lambda b, n: b.append({**copy.deepcopy(find(b, "control-a")), "Id": "9" * 64}),
}


@pytest.mark.parametrize("name", CHANGES)
def test_configuration_changes_alter_the_fingerprint(name):
    before = evaluate(*lab())["LAB-CONTROL-A"]
    boxes, networks = lab()
    CHANGES[name](boxes, networks)
    assert evaluate(boxes, networks)["LAB-CONTROL-A"]["fingerprint"] != before["fingerprint"]


@pytest.mark.parametrize("name", BREAKS)
def test_broken_isolation_is_reported(name):
    boxes, networks = lab()
    BREAKS[name](boxes, networks)
    result = evaluate(boxes, networks)["LAB-CONTROL-A"]
    assert not result["isolated"] and result["problems"]


def test_lab_code_change_alters_the_fingerprint(tmp_path, monkeypatch):
    for name in ("control_app/app.py", "gateway/gateway.py"):
        (tmp_path / "lab" / name).parent.mkdir(parents=True)
        (tmp_path / "lab" / name).write_text("1")
    monkeypatch.setattr(lab_state, "ROOT", tmp_path)
    before = evaluate(*lab())
    (tmp_path / "lab/control_app/app.py").write_text("2")
    after = evaluate(*lab())
    assert before["LAB-CONTROL-A"]["fingerprint"] != after["LAB-CONTROL-A"]["fingerprint"]
    assert before["LAB-JUICE"] == after["LAB-JUICE"]


def test_only_three_fixed_read_only_docker_queries_run(monkeypatch):
    boxes, networks = lab()
    calls = []

    def fake(command, **options):
        calls.append(command[1:])
        assert not options.get("shell") and options["timeout"]
        out = "\n".join(IDS.values()) if command[1] == "ps" else json.dumps(boxes if command[1] == "container" else list(networks.values()))
        return subprocess.CompletedProcess(command, 0, out, "")
    monkeypatch.setattr(lab_state.shutil, "which", lambda _: "docker")
    monkeypatch.setattr(lab_state.subprocess, "run", fake)
    assert all(t["isolated"] for t in inspect_lab().values())
    assert calls == [["ps", "-q", "--no-trunc", "--filter", "label=com.docker.compose.project=suyangje-lab"],
                     ["container", "inspect", *IDS.values()], ["network", "inspect", INNER, EDGE]]


@pytest.mark.parametrize("name,ids", [("containers", ("--help",)), ("containers", ("a; rm -rf /",)), ("containers", ()), ("list", ("a" * 64,)), ("networks", ("A" * 64,))])
def test_queries_refuse_anything_but_docker_ids(monkeypatch, name, ids):
    monkeypatch.setattr(lab_state.subprocess, "run", lambda *_, **__: pytest.fail("must not run"))
    with pytest.raises(LabUnavailable):
        lab_state._query(name, ids)


@pytest.mark.parametrize("failure", ["missing", "timeout", "exit", "garbage"])
def test_unreadable_docker_is_never_treated_as_isolated(monkeypatch, failure):
    def run(command, **_):
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, 1)
        return subprocess.CompletedProcess(command, int(failure == "exit"), "a" * 64 if command[1] == "ps" else "{", "")
    monkeypatch.setattr(lab_state.shutil, "which", lambda _: None if failure == "missing" else "docker")
    monkeypatch.setattr(lab_state.subprocess, "run", run)
    with pytest.raises(LabUnavailable):
        inspect_lab()


def test_failed_verify_leaves_no_old_attestation(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import lab as lab_script

    def fail():
        raise LabUnavailable("x")
    old = tmp_path / "lab_isolation.json"
    old.write_text("{}")
    monkeypatch.setattr(lab_script, "ATTESTATION", old)
    monkeypatch.setattr(lab_script, "inspect_lab", fail)
    with pytest.raises(SystemExit):
        lab_script.verify()
    assert not old.exists()
