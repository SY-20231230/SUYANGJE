"""Composed report, comparison, integrated report and masked exports. Built from stored records only."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse, PlainTextResponse, Response

from ..domain.errors import Conflict
from ..reporting.integrated_markdown import render_integrated
from ..reporting.markdown import render
from ..services.integrated import DEFAULT_SCENARIO, has_runs
from .deps import Svc

router = APIRouter(prefix="/runs/{run_id}")
integrated = APIRouter(prefix="/reports/integrated")
RunId = Annotated[str | None, Query(min_length=1, max_length=80)]
Scenario = Annotated[str, Query(min_length=1, max_length=80)]


def _file(data: dict, markdown: str, name: str, format: str) -> Response:
    if format == "json":
        return JSONResponse(data, headers={"Content-Disposition": f'attachment; filename="{name}.json"'})
    return PlainTextResponse(markdown, media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}.md"'})


@integrated.get("")
def integrated_report(svc: Svc, basis: Literal["latest", "analyzed"] = "latest", before: RunId = None, after: RunId = None, juice: RunId = None,
                      scenario: Scenario = DEFAULT_SCENARIO) -> dict:
    return svc.integrated.build(basis, {"before": before, "after": after, "juice": juice}, scenario)


@integrated.get("/export")
def integrated_export(svc: Svc, basis: Literal["latest", "analyzed"] = "latest", before: RunId = None, after: RunId = None, juice: RunId = None,
                      scenario: Scenario = DEFAULT_SCENARIO, format: Literal["json", "markdown"] = "markdown") -> Response:
    data = svc.integrated.build(basis, {"before": before, "after": after, "juice": juice}, scenario)
    if not has_runs(data):
        raise Conflict("REPORT_NOT_AVAILABLE", "통합 보고서에 넣을 실행이 없습니다.")
    return _file(data, render_integrated(data), "suyangje-integrated", format)


@router.get("/report")
def report(run_id: str, svc: Svc) -> dict:
    return svc.reader.report(run_id)


@router.get("/comparison")
def comparison(run_id: str, svc: Svc) -> dict:
    return {"run_id": run_id, "comparison": svc.reader.comparison(run_id)}


@router.get("/export")
def export(run_id: str, svc: Svc, format: Literal["json", "markdown"] = "markdown") -> Response:
    data = svc.reader.report(run_id)
    if data["report_state"] == "NOT_AVAILABLE":
        raise Conflict("REPORT_NOT_AVAILABLE", "종료된 실행만 내보낼 수 있습니다.")
    return _file(data, render(data), f"suyangje-{data['run']['run_id']}", format)
