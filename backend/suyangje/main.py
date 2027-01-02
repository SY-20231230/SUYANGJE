"""Application factory and local entry point (`python -m suyangje.main`)."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from . import __version__
from .api import analysis, catalog, reports, runs
from .api.deps import Services, guard, write_session_token
from .domain.errors import SuyangjeError
from .domain.ids import new_id
from .persistence.repository import Repository
from .policy.isolation import IsolationGate, LabInspector
from .policy.lab_state import inspect_lab
from .policy.limits import LIMITS, Limits
from .policy.registry import ScenarioCatalog, TargetRegistry
from .services.exchange import AnalysisExchange
from .services.integrated import IntegratedService
from .services.reading import ReadService
from .services.runs import RunService
from .validation.engine import TransportFactory, default_transport

ROOT = Path(__file__).resolve().parents[2]
HOST, PORT = "127.0.0.1", 8010
log = logging.getLogger("suyangje")


def _error(status: int, code: str, message: str, request_id: str, details: list[str] | None = None) -> JSONResponse:
    return JSONResponse({"error": {"error_code": code, "message": message, "request_id": request_id, "details": details or []}}, status)


def init_database(config_dir: Path = ROOT / "config", runtime_dir: Path = ROOT / "runtime") -> tuple[TargetRegistry, ScenarioCatalog, Repository]:
    """Create or update the local database. Also used by setup.ps1."""
    targets, scenarios = TargetRegistry.load(config_dir), ScenarioCatalog.load(config_dir)
    repo = Repository(runtime_dir / "suyangje.sqlite3")
    repo.initialize(targets, scenarios)
    if repo.migration_backup:
        log.warning("database upgraded; the previous version was kept in runtime/backups/%s", repo.migration_backup.name)
    return targets, scenarios, repo


def create_app(config_dir: Path = ROOT / "config", runtime_dir: Path = ROOT / "runtime",
               transport_factory: TransportFactory = default_transport, limits: Limits = LIMITS,
               lab_inspector: LabInspector = inspect_lab) -> FastAPI:
    targets, scenarios, repo = init_database(config_dir, runtime_dir)
    isolation = IsolationGate(runtime_dir / "lab_isolation.json", lab_inspector)
    reader = ReadService(repo, scenarios)
    token = write_session_token(runtime_dir)
    services = Services(
        targets, scenarios, isolation, RunService(repo, targets, scenarios, isolation, config_dir, transport_factory, limits),
        reader, AnalysisExchange(repo, reader, scenarios, runtime_dir / "observations"), IntegratedService(repo, reader, scenarios), token,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        interrupted = repo.close_interrupted()
        if interrupted:
            log.warning("%d interrupted run(s) marked FAILED", interrupted)
        yield
        await services.runs.shutdown()

    app = FastAPI(title="SUYANGJE", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.services = services

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        request.state.request_id = new_id()
        try:
            guard(request, token)
            response = await call_next(request)
        except SuyangjeError as exc:
            response = _error(exc.status, exc.error_code, exc.message, request.state.request_id, exc.details)
        except Exception as exc:
            log.error("request %s failed: %s", request.state.request_id, type(exc).__name__)
            response = _error(500, "INTERNAL_ERROR", "처리 중 오류가 발생했습니다.", request.state.request_id)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(SuyangjeError)
    async def on_domain_error(request: Request, exc: SuyangjeError) -> JSONResponse:
        return _error(exc.status, exc.error_code, exc.message, request.state.request_id, exc.details)

    @app.exception_handler(RequestValidationError)
    async def on_invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Field locations only: the rejected input is never echoed back.
        fields = [".".join(map(str, e["loc"])) + ": " + e["type"] for e in exc.errors()][:10]
        return _error(422, "REQUEST_INVALID", "요청 형식이 올바르지 않습니다.", request.state.request_id, fields)

    @app.exception_handler(HTTPException)
    async def on_http(request: Request, exc: HTTPException) -> JSONResponse:
        return _error(exc.status_code, "HTTP_ERROR", "요청을 처리할 수 없습니다.", request.state.request_id)

    for module in (catalog, runs, analysis, reports):
        app.include_router(module.router, prefix="/api/v1")
    app.include_router(reports.integrated, prefix="/api/v1")
    return app


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs full request URLs
    uvicorn.run(create_app(), host=HOST, port=PORT, log_level="info", access_log=False, server_header=False)


if __name__ == "__main__":
    main()
