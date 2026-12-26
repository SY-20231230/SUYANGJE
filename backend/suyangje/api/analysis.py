"""Review input, analysis import and agent status. Nothing here can start a run."""

from fastapi import APIRouter

from ..domain.contracts import AnalysisImport
from ..domain.enums import AgentId, Phase
from ..domain.errors import ContractViolation
from .deps import Svc

router = APIRouter(prefix="/runs/{run_id}")


@router.get("/analysis-input")
def analysis_input(run_id: str, svc: Svc, agent_id: AgentId | None = None, phase: Phase | None = None) -> dict:
    if agent_id is None and phase is None:
        return svc.exchange.snapshot(run_id)
    if agent_id is None or phase is None:
        raise ContractViolation("ROLE_AND_PHASE_REQUIRED", "agent_id와 phase를 함께 지정하세요.")
    return svc.exchange.role_input(run_id, agent_id, phase)


@router.post("/analysis-import", status_code=201)
def analysis_import(run_id: str, body: AnalysisImport, svc: Svc) -> dict:
    return svc.exchange.accept(run_id, body)


@router.get("/analysis")
def analysis(run_id: str, svc: Svc) -> dict:
    return svc.reader.analysis(run_id)
