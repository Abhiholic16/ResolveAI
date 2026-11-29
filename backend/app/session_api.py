"""HTTP session contract and protected workspace projections."""

import hmac
import re
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from app.auth import (
    SESSION_SECONDS, consume_attempt, csrf_token, dummy_hash, login_slots, read_session,
    revoke, rotate, verify_password,
)
from app.policy import Grant, Principal

router = APIRouter(prefix="/api/v1")
COOKIE = "resolveai_session"


class AuthError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        self.status = status
        self.code = code
        self.message = message


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")

    login: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class Session(Principal):
    csrf_token: str


def request_token(request: Request) -> str | None:
    token = request.cookies.get(COOKIE, "")
    return token if re.fullmatch(r"[A-Za-z0-9_-]{43}", token) else None


def current_principal(request: Request) -> Principal:
    token = request_token(request)
    if token:
        with request.app.state.engine.connect() as connection:
            principal = read_session(connection, token)
        if principal:
            return principal
    raise AuthError(401, "authentication_required", "Sign in to continue.")


@router.post("/session", response_model=Session, tags=["Session"])
def login(payload: Login, request: Request, response: Response) -> Session:
    engine = request.app.state.engine
    settings = request.app.state.settings
    identifier = payload.login.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.@+-]{0,253}", identifier):
        raise AuthError(422, "invalid_input", "Enter a valid login identifier.")
    with engine.begin() as connection:
        accepted = consume_attempt(connection, identifier)
    if not accepted:
        raise AuthError(429, "login_throttled", "Too many sign-in attempts. Try again later.")
    with engine.connect() as connection:
        user = connection.execute(text("""
            SELECT u.id, u.password_hash FROM users u
            JOIN organizations o ON o.id = u.organization_id
            WHERE o.slug = :organization AND u.login = :login AND u.active
        """), {"login": identifier, "organization": settings.auth_organization}).mappings().one_or_none()
    if not login_slots.acquire(blocking=False):
        raise AuthError(429, "login_busy", "Sign-in is busy. Try again shortly.")
    try:
        valid = verify_password(user["password_hash"] if user else dummy_hash, payload.password)
    finally:
        login_slots.release()
    if not valid or user is None:
        raise AuthError(401, "invalid_credentials", "The login or password is incorrect.")
    with engine.begin() as connection:
        token = rotate(connection, user["id"], request_token(request))
        principal = read_session(connection, token)
        if principal is None:
            raise AuthError(401, "invalid_credentials", "The login or password is incorrect.")
    response.set_cookie(
        COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="lax",
        secure=settings.auth_origin.startswith("https://"),
    )
    return Session(**principal.model_dump(), csrf_token=csrf_token(token))


@router.get("/session", tags=["Session"])
def session(request: Request, principal: Principal = Depends(current_principal)) -> Session:
    return Session(**principal.model_dump(), csrf_token=csrf_token(request_token(request)))


@router.delete("/session", status_code=204, tags=["Session"])
def logout(request: Request, principal: Principal = Depends(current_principal)) -> Response:
    with request.app.state.engine.begin() as connection:
        revoke(connection, request_token(request))
    response = Response(status_code=204)
    response.delete_cookie(
        COOKIE, httponly=True, samesite="lax",
        secure=request.app.state.settings.auth_origin.startswith("https://"),
    )
    return response


def validate_unsafe_request(request: Request) -> None:
    if request.headers.get("origin") != request.app.state.settings.auth_origin:
        raise AuthError(403, "origin_denied", "Request origin is not allowed.")
    submitted = request.headers.get("x-csrf-token", "")
    if request.method == "POST" and request.url.path == "/api/v1/session":
        # Pre-session defense: exact Origin and a non-simple header, with no CORS.
        expected = "login"
    else:
        token = request_token(request)
        if token is None:
            raise AuthError(401, "authentication_required", "Sign in to continue.")
        expected = csrf_token(token)
    if not hmac.compare_digest(submitted.encode(), expected.encode()):
        raise AuthError(403, "csrf_denied", "Request verification failed.")


@router.get("/workspace/queues", tags=["Workspace"])
def queues(principal: Principal = Depends(current_principal)) -> list[Grant]:
    grants = [g for g in principal.grants if g.capability == "queue.read"]
    if principal.actor.role != "engineer" or not grants:
        raise AuthError(403, "forbidden", "Engineer queue access is required.")
    return grants


@router.get("/workspace/queues/{queue_id}", tags=["Workspace"])
def queue(queue_id: UUID, principal: Principal = Depends(current_principal)) -> Grant:
    for grant in principal.grants:
        if (principal.actor.role == "engineer" and grant.capability == "queue.read"
                and grant.queue_id == queue_id):
            return grant
    raise AuthError(404, "not_found", "Queue not found.")


@router.get("/workspace/approvals", tags=["Workspace"])
def approval_scopes(principal: Principal = Depends(current_principal)) -> list[Grant]:
    grants = [g for g in principal.grants if g.capability == "approval.review"]
    if not grants:
        raise AuthError(403, "forbidden", "Approval review access is required.")
    return grants


@router.get("/workspace/operations", tags=["Workspace"])
def operations(principal: Principal = Depends(current_principal)) -> dict[str, str]:
    if not principal.allows("operations.read"):
        raise AuthError(403, "forbidden", "Operations access is required.")
    return {"capability": "operations.read"}
