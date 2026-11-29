from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
import logging
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from app.database import DatabaseReadiness, make_engine
from app.settings import Settings

logger = logging.getLogger(__name__)


class Health(BaseModel):
    status: Literal["ok"] = "ok"


class Readiness(BaseModel):
    status: Literal["ready", "unavailable"]


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(settings or Settings())
        try:
            app.state.database = DatabaseReadiness(engine)
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="ResolveAI", version="0.2.2", lifespan=lifespan)

    @app.middleware("http")
    async def request_metadata(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers["X-Request-ID"] = str(uuid4())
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
