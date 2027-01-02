"""Execution limits from VALIDATION_SCENARIOS §3. Not configurable at runtime."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass, replace
from types import MappingProxyType


@dataclass(frozen=True)
class Limits:
    request_timeout_s: float = 5.0
    run_timeout_s: float = 30.0
    max_requests: int = 10
    max_concurrent_runs: int = 1
    max_retries: int = 0
    max_body_bytes: int = 65_536

    def public(self) -> dict:
        return asdict(self)


LIMITS = Limits()
# The one approved exception (v0.2.1): all nine checks in one run. It lives here so that no file in config/ can widen a limit.
SCENARIO_MAX_REQUESTS: Mapping[str, int] = MappingProxyType({"SCN-ALL": 20})


def limits_for(scenario_id: str, base: Limits = LIMITS) -> Limits:
    """Only the number of requests can differ. Time, concurrency and retries are the same for every scenario."""
    return replace(base, max_requests=SCENARIO_MAX_REQUESTS.get(scenario_id, base.max_requests))
