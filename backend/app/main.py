import asyncio
import logging
import re
import time
from contextlib import asynccontextmanager
from collections.abc import Awaitable, Callable
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session, sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.agents.company_evidence import CompanyEvidenceAgent, CompanyEvidenceInterpreter
from app.agents.corrigendum_analysis import CorrigendumAnalysisAgent
from app.agents.ollama_provider import OllamaStructuredLLMProvider
from app.agents.tender_analysis import TenderRequirementInterpreter
from app.agents.tender_llm import LLMTenderAnalysisAgent
from app.api.v1.router import router as api_router
from app.core.config import Settings, settings
from app.core.errors import ApplicationError, problem_response
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.workflows.tender_compliance import (
    TenderComplianceWorkflow,
    build_checkpoint_saver,
)

logger = logging.getLogger("clausewise.http")
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
WORKFLOW_RECOVERY_INTERVAL_SECONDS = 10


def create_app(
    session_factory: sessionmaker[Session] = SessionLocal,
    *,
    app_settings: Settings = settings,
    tender_analysis_agent: TenderRequirementInterpreter | None = None,
    corrigendum_analysis_agent: CorrigendumAnalysisAgent | None = None,
    company_evidence_agent: CompanyEvidenceInterpreter | None = None,
) -> FastAPI:
    provider = OllamaStructuredLLMProvider(
        url=app_settings.ollama_url,
        model=app_settings.ollama_model,
        timeout_seconds=app_settings.ollama_timeout_seconds,
    )
    if app_settings.tender_llm_provider == "ollama":
        if tender_analysis_agent is None:
            tender_analysis_agent = LLMTenderAnalysisAgent(provider)
        if corrigendum_analysis_agent is None:
            corrigendum_analysis_agent = CorrigendumAnalysisAgent(provider)
    if company_evidence_agent is None:
        company_evidence_agent = CompanyEvidenceAgent(provider)

    configure_logging(app_settings.log_level)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        checkpointer, checkpoint_connection = build_checkpoint_saver(
            app_settings.workflow_checkpoint_db_path
        )
        workflow_runner = TenderComplianceWorkflow(
            session_factory,
            app_settings,
            tender_analysis_agent=tender_analysis_agent,
            corrigendum_analysis_agent=corrigendum_analysis_agent,
            company_evidence_agent=company_evidence_agent,
            checkpointer=checkpointer,
        )
        application.state.workflow_runner = workflow_runner
        application.state.ollama_provider = provider
        recovery_tasks: dict[UUID, asyncio.Task[None]] = {}

        async def execute_recovery(workflow_id: UUID) -> None:
            try:
                await asyncio.to_thread(
                    workflow_runner.execute,
                    workflow_id,
                    mode="recover",
                )
            except Exception:
                logger.exception(
                    "workflow_recovery_failed",
                    extra={"workflow_id": str(workflow_id)},
                )

        async def recover_workflows_periodically() -> None:
            while True:
                for workflow_id, task in list(recovery_tasks.items()):
                    if task.done():
                        recovery_tasks.pop(workflow_id, None)
                try:
                    workflow_ids = await asyncio.to_thread(
                        workflow_runner.recoverable_workflows
                    )
                except Exception:
                    logger.exception("workflow_recovery_scan_failed")
                    workflow_ids = []
                for workflow_id in workflow_ids:
                    if workflow_id not in recovery_tasks:
                        recovery_tasks[workflow_id] = asyncio.create_task(
                            execute_recovery(workflow_id)
                        )
                await asyncio.sleep(WORKFLOW_RECOVERY_INTERVAL_SECONDS)

        recovery_loop = asyncio.create_task(recover_workflows_periodically())
        try:
            yield
        finally:
            recovery_loop.cancel()
            try:
                await recovery_loop
            except asyncio.CancelledError:
                pass
            if recovery_tasks:
                await asyncio.gather(*recovery_tasks.values(), return_exceptions=True)
            checkpoint_connection.close()

    application = FastAPI(title=app_settings.app_name, lifespan=lifespan)
    application.state.app_settings = app_settings
    application.state.session_factory = session_factory
    application.state.tender_analysis_agent = tender_analysis_agent
    application.state.corrigendum_analysis_agent = corrigendum_analysis_agent
    application.state.company_evidence_agent = company_evidence_agent
    application.state.workflow_runner = None
    application.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Request-ID", "Authorization"],
    )

    @application.middleware("http")
    async def request_logging(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        candidate = request.headers.get("x-request-id", "")
        trace_id = candidate if REQUEST_ID_PATTERN.fullmatch(candidate) else str(uuid4())
        request.state.trace_id = trace_id
        started = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers["X-Request-ID"] = trace_id
        logger.info(
            "http_request",
            extra={
                "request_id": trace_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response

    @application.exception_handler(ApplicationError)
    async def application_error_handler(
        request: Request, exc: ApplicationError
    ) -> JSONResponse:
        return problem_response(
            request,
            status_code=exc.status_code,
            code=exc.code,
            title=exc.title,
            detail=exc.detail,
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = [
            {
                "field": ".".join(str(part) for part in error["loc"]),
                "message": error["msg"],
                "code": error["type"],
            }
            for error in exc.errors()
        ]
        return problem_response(
            request,
            status_code=422,
            code="validation_error",
            title="Request validation failed",
            detail="One or more request fields are invalid.",
            errors=errors,
        )

    @application.exception_handler(StarletteHTTPException)
    async def http_error_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        title = "Not found" if exc.status_code == 404 else "Request failed"
        return problem_response(
            request,
            status_code=exc.status_code,
            code=f"http_{exc.status_code}",
            title=title,
            detail=str(exc.detail),
        )

    @application.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_exception", extra={"request_id": request.state.trace_id})
        return problem_response(
            request,
            status_code=500,
            code="internal_error",
            title="Internal server error",
            detail="The request could not be completed.",
        )

    application.include_router(api_router, prefix=app_settings.api_v1_prefix)

    @application.get(f"{app_settings.api_v1_prefix}/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return application


app = create_app()
