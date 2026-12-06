import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from mxready import __version__
from mxready.api import rules_router, scans_router
from mxready.api.dashboard import router as dashboard_router
from mxready.api.middleware import (
    RateLimitMiddleware,
    RequestBodyLimitMiddleware,
)
from mxready.api.workspace import router as workspace_router
from mxready.config import Settings
from mxready.errors import MxReadyError
from mxready.logging_setup import setup_logging
from mxready.persistence.sqlite import SQLiteStore
from mxready.repository.git_client import GitClient
from mxready.repository.identity import build_providers
from mxready.scanning.analyzer import ScanAnalyzer
from mxready.scanning.rule_loader import load_rule_catalog
from mxready.services.scans import ScanService
from mxready.services.worker import ScanWorker

_ERROR_STATUS_CODES = {
    "INVALID_REPOSITORY_URL": 400,
    "UNSUPPORTED_REPOSITORY_HOST": 400,
    "INVALID_GIT_REF": 400,
    "SCAN_NOT_FOUND": 404,
    "VERIFICATION_NOT_FOUND": 404,
    "CHECKLIST_ITEM_NOT_FOUND": 404,
    "FINDING_NOT_FOUND": 404,
    "SCAN_NOT_COMPLETED": 409,
    "VERIFICATION_COMMIT_MISMATCH": 409,
    "UPLOAD_TOO_LARGE": 413,
    "VERIFICATION_SCHEMA_INVALID": 422,
    "SCAN_LIMIT_REACHED": 429,
    "RATE_LIMITED": 429,
}

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, *, start_worker: bool = True) -> FastAPI:
    resolved = settings or Settings.from_env()
    setup_logging(resolved.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        resolved.data_dir.mkdir(parents=True, exist_ok=True)
        resolved.temp_dir.mkdir(parents=True, exist_ok=True)
        app.state.settings = resolved
        store = SQLiteStore(resolved.data_dir / "mxready.db")
        store.initialize()
        if resolved.scan_retention_days > 0:
            pruned = store.prune_old_scans(resolved.scan_retention_days)
            if pruned:
                logger.info(
                    "pruned old scan records",
                    extra={"count": pruned, "retention_days": resolved.scan_retention_days},
                )
        app.state.store = store
        providers = build_providers(resolved.allowed_hosts)
        catalog = load_rule_catalog(
            resolved.rules_dir,
            extra_directory=resolved.extra_rules_dir,
        )
        app.state.rule_catalog = catalog
        analyzer = ScanAnalyzer(
            catalog,
            providers=providers,
            enable_prefilter=resolved.prefilter_enabled,
            reuse_regex_worker=True,
        )
        app.state.scan_service = ScanService(
            store,
            GitClient(),
            analyzer,
            resolved,
            providers=providers,
        )
        worker = ScanWorker(app.state.scan_service)
        if start_worker:
            worker.start()
        try:
            yield
        finally:
            try:
                if start_worker:
                    await run_in_threadpool(worker.stop)
            finally:
                await run_in_threadpool(analyzer.close)

    app = FastAPI(title="MXReady", version=__version__, lifespan=lifespan)
    if resolved.rate_limit_enabled:
        app.add_middleware(RateLimitMiddleware, limit=resolved.rate_limit_per_minute)
    app.add_middleware(
        RequestBodyLimitMiddleware,
        max_bytes=resolved.max_request_bytes,
    )
    app.include_router(scans_router, prefix="/api")
    app.include_router(workspace_router, prefix="/api")
    app.include_router(rules_router, prefix="/api")
    app.include_router(dashboard_router, prefix="/api")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.exception_handler(MxReadyError)
    async def handle_mxready_error(
        request: Request,
        error: MxReadyError,
    ) -> JSONResponse:
        del request
        return JSONResponse(
            status_code=_ERROR_STATUS_CODES.get(error.code, 500),
            content={
                "error": {
                    "code": error.code,
                    "message": error.message,
                    "details": error.details,
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def handle_request_validation(
        request: Request,
        error: RequestValidationError,
    ) -> JSONResponse:
        del request, error
        return JSONResponse(
            status_code=400,
            content={
                "error": {
                    "code": "INVALID_REQUEST",
                    "message": "The request body or path parameters are invalid.",
                    "details": {},
                }
            },
        )

    _mount_built_frontend(app, resolved.frontend_dist)
    return app


class _ImmutableStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope) -> Response:
        response = await super().get_response(path, scope)
        if response.status_code < 400:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            response.headers["X-Content-Type-Options"] = "nosniff"
        return response


def _mount_built_frontend(app: FastAPI, frontend_dist: Path) -> None:
    index_path = frontend_dist / "index.html"
    if not index_path.is_file():
        return

    assets_path = frontend_dist / "assets"
    if assets_path.is_dir():
        app.mount(
            "/assets",
            _ImmutableStaticFiles(directory=assets_path),
            name="frontend-assets",
        )

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        return FileResponse(
            index_path,
            media_type="text/html",
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )
