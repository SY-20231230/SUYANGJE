import asyncio
import dataclasses

import httpx

from suyangje.domain.enums import RunState, Verdict
from suyangje.main import ROOT
from suyangje.policy.limits import LIMITS
from suyangje.policy.registry import ScenarioCatalog
from suyangje.validation.engine import RequestGate, execute

from .test_policy import A


def test_T006_cancel_between_requests_also_stops_the_run():
    """No request is in flight here, so only the check before each send can stop it."""
    sent, results = [], []
    checks = list(ScenarioCatalog.load(ROOT / "config").checks.values())

    async def scenario():
        gate = RequestGate(A, httpx.MockTransport(lambda r: sent.append(r) or httpx.Response(200, json={"configuration_version": A.configuration_version})))

        def record(result):
            results.append(result.outcome.verdict)
            if len(results) == 1:
                gate.cancel()
        state = await execute(checks, A, gate, record)
        await gate.aclose()
        return state

    assert asyncio.run(scenario()) == (RunState.CANCELLED, "USER_CANCELLED")
    assert len(sent) == 1 and results == [Verdict.PASS] + [Verdict.SKIPPED] * (len(checks) - 1)


def test_T007_run_limit_ends_the_run_even_if_the_timer_fires_early(monkeypatch):
    """Windows timers can fire up to one clock tick before the deadline."""
    sent = []

    async def hang(request):
        sent.append(request)
        await asyncio.sleep(30)

    async def early(task, _timeout):
        await asyncio.sleep(0.01)
        task.cancel()
        raise TimeoutError

    async def scenario():
        gate = RequestGate(A, httpx.MockTransport(hang), dataclasses.replace(LIMITS, run_timeout_s=1.0))
        monkeypatch.setattr(asyncio, "wait_for", early)
        state = await execute(list(ScenarioCatalog.load(ROOT / "config").checks.values()), A, gate, lambda r: None)
        await gate.aclose()
        return state

    assert asyncio.run(scenario()) == (RunState.LIMIT_REACHED, "RUN_TIME_LIMIT")
    assert len(sent) == 1
