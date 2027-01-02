"""Fixtures. No test here opens a socket: the target is always an in-process fake."""

import importlib.util
import json
import shutil
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from suyangje.main import ROOT, create_app
from suyangje.policy.limits import LIMITS

LAB = {"LAB-JUICE": 8101, "LAB-CONTROL-A": 8102, "LAB-CONTROL-B": 8103}


def _control_app():
    spec = importlib.util.spec_from_file_location("control_app", ROOT / "lab" / "control_app" / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def lab_state(isolated=True, version=1):
    return {t: {"isolated": isolated, "fingerprint": f"fp-{t}-{version}"} for t in LAB}


class FakeLab:
    """Records every request and answers like the real control app."""

    def __init__(self):
        self.app = _control_app()
        self.requests: list[httpx.Request] = []
        self.state = lab_state()  # what a Docker inspection would report
        self.override = None  # async callable(request) -> httpx.Response | None

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.override:
            response = await self.override(request)
            if response is not None:
                return response
        if request.url.port == LAB["LAB-JUICE"]:
            return httpx.Response(200, text="<html>shop</html>")
        self.app.HARDENED = request.url.port == LAB["LAB-CONTROL-B"]
        self.app.CONFIGURATION_VERSION = "control-b-0.1.0" if self.app.HARDENED else "control-a-0.1.0"
        query = {k: [v] for k, v in request.url.params.items()}
        status, body = self.app.route(request.url.path, query)
        return httpx.Response(status, json=body, headers=self.app.security_headers(request.url.path, status))


class Harness:
    def __init__(self, runtime: Path, lab: FakeLab, limits=LIMITS, config: Path = ROOT / "config"):
        self.runtime, self.lab = runtime, lab
        self.app = create_app(config, runtime, lambda: httpx.MockTransport(lab), limits, lambda: lab.state)
        self.token = (runtime / "session.token").read_text()
        self.http = TestClient(self.app, base_url="http://127.0.0.1:8010", headers={"X-Suyangje-Session": self.token})
        self.http.__enter__()

    def close(self):
        self.http.__exit__(None, None, None)

    def get(self, path, status=200):
        r = self.http.get("/api/v1" + path)
        assert r.status_code == status, r.text
        return r.json()

    def post(self, path, body=None, status=None):
        r = self.http.post("/api/v1" + path, json=body or {})
        if status is not None:
            assert r.status_code == status, r.text
        return r

    def scope(self, target, scenario=None):
        return {"target_id": target, "scenario_id": scenario or ("SCN-001" if target == "LAB-JUICE" else "SCN-002"), "scenario_version": "0.1.0"}

    def begin(self, target, previous=None, scenario=None):
        body = self.scope(target, scenario)
        ref = self.post("/approvals", {**body, "previous_run_id": previous}, 201).json()["approval_reference"]
        path = f"/runs/{previous}/revalidate" if previous else "/runs"
        return self.post(path, {**body, "approval_reference": ref}, 202).json()["run_id"]

    def finish(self, run_id):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            run = self.get(f"/runs/{run_id}")
            if run["state"] not in ("REQUESTED", "RUNNING"):
                return run
            time.sleep(0.01)
        raise AssertionError("run did not finish")

    def run(self, target, previous=None, scenario=None):
        return self.finish(self.begin(target, previous, scenario))

    def verdicts(self, run_id):
        return {r["check_id"]: r["verdict"] for r in self.get(f"/runs/{run_id}/results")["results"]}

    def db_text(self):
        import sqlite3
        conn = sqlite3.connect(self.runtime / "suyangje.sqlite3")
        try:
            return "\n".join(conn.iterdump())
        finally:
            conn.close()


def make_config(folder: Path, change=None) -> Path:
    """A private copy of the public configuration, optionally edited. The user's own file is never touched."""
    folder.mkdir(exist_ok=True)
    for name in ("catalog.json", "scenarios.json"):
        shutil.copy(ROOT / "config" / name, folder / name)
    data = json.loads((ROOT / "config/target_profiles.example.json").read_text("utf-8"))
    if change:
        change({t["target_id"]: t for t in data["targets"]})
    (folder / "target_profiles.json").write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    return folder


def attest(runtime: Path, *, hours=1, isolated=True, version=1):
    now = datetime.now(UTC)
    (runtime / "lab_isolation.json").write_text(json.dumps({
        "verified_at": now.isoformat(), "expires_at": (now + timedelta(hours=hours)).isoformat(),
        "targets": lab_state(isolated, version),
    }), "utf-8")


@pytest.fixture
def lab():
    return FakeLab()


@pytest.fixture
def make(tmp_path, lab):
    opened = []

    def build(**kwargs):
        attest(tmp_path)
        if "config" not in kwargs:  # never the user's own profile file, or results would depend on it
            kwargs["config"] = make_config(tmp_path / "default-config")
        h = Harness(tmp_path, lab, **kwargs)
        opened.append(h)
        return h

    yield build
    for h in opened:
        h.close()


@pytest.fixture
def h(make):
    return make()
