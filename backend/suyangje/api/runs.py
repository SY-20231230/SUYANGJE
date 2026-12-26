"""Approvals, runs, cancellation and re-validation."""

from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from .deps import Svc

router = APIRouter()
Id = Annotated[str, Field(min_length=1, max_length=80)]


class ScopeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_id: Id
    scenario_id: Id
    scenario_version: Id


class ApprovalRequest(ScopeRequest):
    previous_run_id: Id | None = None


class RunRequest(ScopeRequest):
    approval_reference: Id


@router.post("/approvals", status_code=201)
def issue_approval(body: ApprovalRequest, svc: Svc) -> dict:
    return svc.runs.issue_approval(body.target_id, body.scenario_id, body.scenario_version, body.previous_run_id)


@router.post("/runs", status_code=202)
async def start_run(body: RunRequest, svc: Svc) -> dict:
    return {"run_id": await svc.runs.start(body.target_id, body.scenario_id, body.scenario_version, body.approval_reference)}


@router.get("/runs")
def list_runs(svc: Svc, limit: Annotated[int, Query(ge=1, le=200)] = 50, target_id: Id | None = None) -> dict:
    return {"runs": svc.reader.runs(limit, target_id)}


@router.get("/runs/{run_id}")
def get_run(run_id: str, svc: Svc) -> dict:
    return svc.reader.run(run_id)


@router.post("/runs/{run_id}/cancel", status_code=202)
async def cancel_run(run_id: str, svc: Svc) -> dict:
    svc.runs.cancel(run_id)
    return {"run_id": run_id, "cancel_requested": True}


@router.get("/runs/{run_id}/results")
def get_results(run_id: str, svc: Svc) -> dict:
    return {"run_id": run_id, "results": svc.reader.results(run_id)}


@router.post("/runs/{run_id}/revalidate", status_code=202)
async def revalidate(run_id: str, body: RunRequest, svc: Svc) -> dict:
    new_run = await svc.runs.start(body.target_id, body.scenario_id, body.scenario_version, body.approval_reference, previous_run_id=run_id)
    return {"run_id": new_run, "previous_run_id": run_id}
