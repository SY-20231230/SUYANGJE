"""Execution limits from VALIDATION_SCENARIOS §3. Not configurable at runtime."""

from dataclasses import asdict, dataclass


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
