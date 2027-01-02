"""ScopePolicy: hard-coded execution boundary.

A local profile file can describe a target but can never widen this allowlist.
"""

import httpx

from ..domain.catalog import Scenario, TargetProfile
from ..domain.errors import PolicyRejected

APPROVED_ORIGINS: dict[str, tuple[str, str, int]] = {
    "LAB-JUICE": ("http", "127.0.0.1", 8101),
    "LAB-CONTROL-A": ("http", "127.0.0.1", 8102),
    "LAB-CONTROL-B": ("http", "127.0.0.1", 8103),
}
APPROVED_CHECKS = frozenset(f"CHECK-00{n}" for n in range(1, 10))
# A manual fix may be re-validated on the hardened control app (EXP-03).
REVALIDATION_PAIRS = frozenset({("LAB-CONTROL-A", "LAB-CONTROL-B")})


class ScopeViolation(Exception):
    """A request left the approved scope. Raised before anything is sent."""


def _origin(url: httpx.URL) -> tuple[str, str, int | None]:
    return url.scheme, url.host, url.port


def assert_profile_in_scope(profile: TargetProfile) -> None:
    url = httpx.URL(profile.base_url)
    if _origin(url) != APPROVED_ORIGINS.get(profile.target_id) or url.path not in ("", "/") or url.userinfo:
        raise PolicyRejected("PROFILE_OUT_OF_SCOPE", "대상 프로필의 주소가 승인된 로컬 랩 범위를 벗어났습니다.")
    if any(not p.startswith("/") or p.startswith("//") or "?" in p or ".." in p for p in profile.policies.paths()):
        raise PolicyRejected("PROFILE_OUT_OF_SCOPE", "대상 프로필에 허용되지 않는 경로가 있습니다.")


def assert_combination(profile: TargetProfile, scenario: Scenario) -> None:
    if profile.target_id not in scenario.target_ids:
        raise PolicyRejected("CHECK_NOT_ALLOWED_FOR_TARGET", "이 대상에 허용되지 않은 시나리오입니다. 요청을 전송하지 않았습니다.")


def assert_revalidation(previous_target: str, target_id: str) -> None:
    if previous_target != target_id and (previous_target, target_id) not in REVALIDATION_PAIRS:
        raise PolicyRejected("REVALIDATION_TARGET_MISMATCH", "재검증은 같은 대상 또는 통제 앱 A→B 전환만 허용합니다.")


class ScopedTransport(httpx.AsyncBaseTransport):
    """Last gate before the socket: refuses anything but declared GETs to one origin."""

    def __init__(self, profile: TargetProfile, inner: httpx.AsyncBaseTransport):
        self._origin = APPROVED_ORIGINS[profile.target_id]
        self._paths = profile.policies.paths()
        self._inner = inner

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if (
            request.method != "GET"
            or _origin(request.url) != self._origin
            or request.url.path not in self._paths
            or request.url.userinfo
        ):
            raise ScopeViolation
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()
