"""Targets and scenarios: read-only views of the fixed catalog."""

from fastapi import APIRouter

from .. import __version__
from ..policy.limits import LIMITS
from .deps import Svc

router = APIRouter()


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


@router.get("/targets")
def targets(svc: Svc) -> dict:
    return {
        "targets": [
            {**t.model_dump(exclude={"policies", "base_url"}), "isolation": svc.isolation.status(t.target_id)}
            for t in svc.targets.all()
        ]
    }


@router.get("/scenarios")
def scenarios(svc: Svc) -> dict:
    return {
        "catalog_version": svc.scenarios.version,
        "limits": LIMITS.public(),
        "scenarios": [
            {**s.model_dump(exclude={"check_ids"}), "checks": [svc.scenarios.check(c).model_dump() for c in s.check_ids]}
            for s in svc.scenarios.scenarios.values()
        ],
        "unsupported_levels": [
            {"level": 3, "name": "본대", "agent": "내호아"},
            {"level": 4, "name": "별동대", "agent": "우중문"},
        ],
    }
