"""Single-use, short-lived approvals bound to one exact scope."""

import secrets
import time
from dataclasses import dataclass

from ..domain.errors import PolicyRejected

APPROVAL_TTL_S = 180


@dataclass(frozen=True)
class ApprovedScope:
    target_id: str
    configuration_version: str
    scenario_id: str
    scenario_version: str
    catalog_version: str
    previous_run_id: str | None
    criteria_hash: str
    target_config_hash: str


class ApprovalStore:
    """In memory on purpose: a restart invalidates every outstanding approval."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._pending: dict[str, tuple[ApprovedScope, float, str]] = {}

    def issue(self, scope: ApprovedScope, lab_fingerprint: str) -> str:
        now = self._clock()
        self._pending = {k: v for k, v in self._pending.items() if v[1] > now}
        reference = "APR-" + secrets.token_hex(16)
        self._pending[reference] = (scope, now + APPROVAL_TTL_S, lab_fingerprint)
        return reference

    def consume(self, reference: str, scope: ApprovedScope) -> str:
        """Spend the approval. Returns the lab configuration it was given for."""
        entry = self._pending.pop(reference, None)
        if entry is None or entry[1] <= self._clock():
            raise PolicyRejected("APPROVAL_INVALID", "유효한 실행 승인이 없습니다. 범위를 다시 확인하고 승인하세요.")
        if entry[0] != scope:
            raise PolicyRejected("APPROVAL_SCOPE_MISMATCH", "승인한 범위와 실행 요청이 다릅니다. 요청을 전송하지 않았습니다.")
        return entry[2]
