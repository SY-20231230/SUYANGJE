"""Composed report, comparison and masked export."""

from typing import Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse, PlainTextResponse, Response

from ..domain.errors import Conflict
from ..reporting.markdown import render
from .deps import Svc

router = APIRouter(prefix="/runs/{run_id}")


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
    name = f"suyangje-{data['run']['run_id']}"
    if format == "json":
        return JSONResponse(data, headers={"Content-Disposition": f'attachment; filename="{name}.json"'})
    return PlainTextResponse(render(data), media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}.md"'})
