from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
import logging
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from app.knowledge_api import router as knowledge_router
from app.database import DatabaseReadiness, make_engine
from app.settings import Settings
from app.ticket_api import operations, router as ticket_router
from app.session_api import AuthError, router, validate_unsafe_request

logger = logging.getLogger(__name__)


class Health(BaseModel):
    status: Literal["ok"] = "ok"


class Readiness(BaseModel):
    status: Literal["ready", "unavailable"]


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = settings or Settings()
        engine = make_engine(app.state.settings)
        app.state.engine = engine
        try:
            app.state.database = DatabaseReadiness(engine)
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="ResolveAI", version="0.2.4", lifespan=lifespan)

    app.include_router(router)
    app.include_router(ticket_router)
    app.include_router(operations)
    app.include_router(knowledge_router)

    @app.exception_handler(AuthError)
    async def auth_error(request: Request, error: AuthError) -> JSONResponse:
        return JSONResponse(
            {"code": error.code, "message": error.message, "request_id": request.state.request_id},
            status_code=error.status,
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, error: RequestValidationError) -> JSONResponse:
        return await auth_error(request, AuthError(422, "invalid_input", "Check the submitted fields."))

    @app.exception_handler(SQLAlchemyError)
    async def store_unavailable(request: Request, error: SQLAlchemyError) -> JSONResponse:
        logger.warning("Request storage failed (%s)", type(error).__name__)
        return await auth_error(request, AuthError(503, "storage_unavailable", "Service temporarily unavailable."))

    @app.middleware("http")
    async def request_metadata(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.request_id = str(uuid4())
        try:
            if request.url.path.startswith("/api/") and request.method not in {"GET", "HEAD", "OPTIONS"}:
                validate_unsafe_request(request)
            response = await call_next(request)
        except AuthError as error:
            response = await auth_error(request, error)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/v1/health", tags=["Operations"])
    def health() -> Health:
        return Health()

    @app.get("/api/v1/ready", tags=["Operations"], responses={503: {"model": Readiness}})
    def readiness(request: Request, response: Response) -> Readiness:
        try:
            if request.app.state.database.is_ready():
                return Readiness(status="ready")
        except SQLAlchemyError as error:
            logger.warning("Database readiness check failed (%s)", type(error).__name__)
        response.status_code = 503
        return Readiness(status="unavailable")

    return app
