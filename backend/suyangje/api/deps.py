"""Shared objects for the routers, and the local-only request guard."""

import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, Request

from ..domain.errors import PolicyRejected
from ..policy.isolation import IsolationGate
from ..policy.registry import ScenarioCatalog, TargetRegistry
from ..services.integrated import IntegratedService
from ..services.exchange import AnalysisExchange
from ..services.reading import ReadService
from ..services.runs import RunService

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})
UI_ORIGINS = frozenset({"http://127.0.0.1:5173", "http://localhost:5173"})
SESSION_HEADER = "X-Suyangje-Session"


@dataclass(frozen=True)
class Services:
    targets: TargetRegistry
    scenarios: ScenarioCatalog
    isolation: IsolationGate
    runs: RunService
    reader: ReadService
    exchange: AnalysisExchange
    integrated: IntegratedService
    session_token: str


def write_session_token(runtime: Path) -> str:
    """New token per backend start. The dev proxy and scripts read it from runtime/."""
    token = secrets.token_urlsafe(32)
    runtime.mkdir(parents=True, exist_ok=True)
    (runtime / "session.token").write_text(token, "utf-8")
    return token


def guard(request: Request, token: str) -> None:
    """Blocks DNS rebinding, cross-site requests and callers outside this session."""
    if urlsplit("//" + request.headers.get("host", "")).hostname not in LOCAL_HOSTS:
        raise PolicyRejected("HOST_NOT_ALLOWED", "로컬 주소로만 접근할 수 있습니다.")
    origin = request.headers.get("origin")
    if origin is not None and origin not in UI_ORIGINS:
        raise PolicyRejected("ORIGIN_NOT_ALLOWED", "허용되지 않은 출처의 요청입니다.")
    if request.url.path != "/api/v1/health" and not secrets.compare_digest(request.headers.get(SESSION_HEADER, "").encode(), token.encode()):
        raise PolicyRejected("SESSION_REQUIRED", "로컬 관리자 세션이 필요합니다. 대시보드 또는 제공된 스크립트를 사용하세요.")


def get_services(request: Request) -> Services:
    return request.app.state.services


Svc = Annotated[Services, Depends(get_services)]
