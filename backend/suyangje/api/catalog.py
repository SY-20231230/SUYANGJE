"""Targets and scenarios: read-only views of the fixed catalog."""

from fastapi import APIRouter

from .. import __version__
from ..domain.agents import AGENTS, LEVEL_NAMES
from ..domain.display import CONTROL_NOTE, check_name, scenario_name, target_name
from ..policy.fingerprint import plan
from ..policy.limits import LIMITS, limits_for
from .deps import Svc

router = APIRouter()


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


@router.get("/targets")
def targets(svc: Svc) -> dict:
    return {
        "targets": [
            {
                **t.model_dump(exclude={"policies", "base_url"}), "display_name": target_name(t.target_id), "isolation": svc.isolation.status(t.target_id),
                "plans": {s.scenario_id: plan(t, s, svc.scenarios) for s in svc.scenarios.scenarios.values() if t.target_id in s.target_ids},
            }
            for t in svc.targets.all()
        ],
        "control_note": CONTROL_NOTE,
    }


@router.get("/scenarios")
def scenarios(svc: Svc) -> dict:
    return {
        "catalog_version": svc.scenarios.version,
        "limits": LIMITS.public(),
        "scenarios": [
            {**s.model_dump(exclude={"check_ids"}), "display_name": scenario_name(s.scenario_id), "max_requests": limits_for(s.scenario_id).max_requests,
             "checks": [{**svc.scenarios.check(c).model_dump(), "display_name": check_name(c)} for c in s.check_ids]}
            for s in svc.scenarios.scenarios.values()
        ],
        "unsupported_levels": [{"level": a.stage, "name": LEVEL_NAMES[a.stage], "agent": a.name} for a in AGENTS.values() if not a.supported],
    }
