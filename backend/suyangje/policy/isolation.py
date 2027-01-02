"""Lab isolation gate.

`scripts/lab.py verify` inspects the running Docker lab and writes a short-lived
attestation with a fingerprint of each target's configuration. The gate reads the lab
again before an approval and before a run. Without a current attestation that still
matches the live lab, no validation request is sent.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from ..domain.errors import PolicyRejected
from .lab_state import LabUnavailable, inspect_lab

VERIFY_COMMAND = r".\.venv\Scripts\python.exe scripts\lab.py verify"
LabInspector = Callable[[], dict[str, dict]]


class IsolationGate:
    def __init__(self, path: Path, inspect: LabInspector = inspect_lab):
        self._path = path
        self._inspect = inspect

    def _read(self, target_id: str) -> tuple[dict, str | None]:
        try:
            data = json.loads(self._path.read_text("utf-8"))
            expires = datetime.fromisoformat(data["expires_at"])
            entry = data["targets"][target_id]
            isolated, fingerprint = entry["isolated"], entry["fingerprint"]
            expired = expires <= datetime.now(UTC)
        except (OSError, ValueError, KeyError, TypeError):
            return {"verified": False, "reason": "격리 확인 기록이 없습니다."}, None
        if expired:
            return {"verified": False, "reason": "격리 확인 기록이 만료되었습니다."}, None
        if isolated is not True or not isinstance(fingerprint, str):
            return {"verified": False, "reason": "격리 조건을 충족하지 못했습니다."}, None
        return {"verified": True, "reason": None, "verified_at": data.get("verified_at"), "expires_at": data["expires_at"]}, fingerprint

    def status(self, target_id: str) -> dict:
        """What the attestation says. Cheap, for display; `require` is what decides."""
        return self._read(target_id)[0]

    def require(self, target_id: str) -> str:
        """Compare the live lab with the attestation. Returns the fingerprint both agree on."""
        status, attested = self._read(target_id)
        if attested is None:
            raise self._refuse("ISOLATION_UNVERIFIED", status["reason"])
        try:
            live = self._inspect()[target_id]
        except LabUnavailable:
            raise self._refuse("LAB_STATE_UNKNOWN", "Docker에서 현재 랩 구성을 확인하지 못했습니다.") from None
        if live["isolated"] is not True or live["fingerprint"] != attested:
            self._path.unlink(missing_ok=True)  # the attestation describes a lab that no longer exists
            raise self._refuse("LAB_CHANGED", "격리를 확인한 뒤 랩 구성이 바뀌었습니다.")
        return attested

    def recheck(self, target_id: str, approved: str) -> tuple[str, str | None]:
        """After a run: is this still the lab that was approved? An expired attestation is not a lab change."""
        try:
            live = self._inspect()[target_id]
        except LabUnavailable:
            return "UNKNOWN", None
        if live["isolated"] is True and live["fingerprint"] == approved:
            return "MATCHED", live["fingerprint"]
        if self._read(target_id)[1] == approved:
            self._path.unlink(missing_ok=True)  # it vouches for the lab that is gone
        return "CHANGED", live["fingerprint"]

    @staticmethod
    def _refuse(code: str, reason: str) -> PolicyRejected:
        return PolicyRejected(code, f"{reason} 프로젝트 폴더에서 {VERIFY_COMMAND} 명령으로 랩 격리를 다시 확인하세요. 요청을 전송하지 않았습니다.")
