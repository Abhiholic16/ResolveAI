"""Session persistence and login rate limiting."""

import hashlib
import hmac
import secrets
from threading import BoundedSemaphore
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import Connection, text

from app.policy import Actor, Grant, Principal

passwords = PasswordHasher()
dummy_hash = passwords.hash(secrets.token_urlsafe(32))
SESSION_SECONDS = 8 * 60 * 60
login_slots = BoundedSemaphore(4)


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def csrf_token(token: str) -> str:
    return hmac.new(token.encode(), b"resolveai:csrf:v1", "sha256").hexdigest()


def verify_password(encoded: str, password: str) -> bool:
    try:
        return passwords.verify(encoded, password)
    except (VerificationError, InvalidHashError):
        return False


def read_session(connection: Connection, token: str) -> Principal | None:
    rows = connection.execute(text("""
        SELECT u.id, u.organization_id, u.display_name, u.role,
               g.capability, g.queue_id, q.name AS queue_name
        FROM sessions s JOIN users u ON u.id = s.user_id
        LEFT JOIN grants g ON g.organization_id = u.organization_id AND g.user_id = u.id
          AND g.revoked_at IS NULL AND g.valid_from <= now()
          AND (g.expires_at IS NULL OR g.expires_at > now())
        LEFT JOIN queues q ON q.organization_id = g.organization_id AND q.id = g.queue_id
        WHERE s.token_hash = :digest AND s.revoked_at IS NULL
          AND s.expires_at > now() AND u.active
        ORDER BY g.capability, q.name, g.queue_id
    """), {"digest": token_hash(token)}).mappings().all()
    if not rows:
        return None
    return Principal(
        actor=Actor.model_validate(dict(rows[0])),
        grants=[Grant.model_validate(dict(row)) for row in rows if row["capability"]],
    )


def revoke(connection: Connection, token: str) -> None:
    connection.execute(text("""
        UPDATE sessions SET revoked_at = now() WHERE token_hash = :digest AND revoked_at IS NULL
    """), {"digest": token_hash(token)})


def rotate(connection: Connection, user_id: UUID, prior_token: str | None) -> str:
    if prior_token:
        revoke(connection, prior_token)
    token = secrets.token_urlsafe(32)
    connection.execute(text("""
        INSERT INTO sessions (token_hash, user_id, expires_at)
        VALUES (:digest, :user_id, now() + :seconds * interval '1 second')
    """), {"digest": token_hash(token), "user_id": user_id, "seconds": SESSION_SECONDS})
    return token


def consume_attempt(connection: Connection, login: str) -> bool:
    # A shared budget bounds hashing under fabricated logins. Both counters are
    # atomic and shared by every API process.
    for key, limit, seconds in [("global", 60, 60), ("login:" + login, 5, 300)]:
        accepted = connection.scalar(text("""
            INSERT INTO login_limits (bucket, window_start, attempts)
            VALUES (:bucket, clock_timestamp(), 1)
            ON CONFLICT (bucket) DO UPDATE SET
                attempts = CASE WHEN login_limits.window_start <=
                    clock_timestamp() - :seconds * interval '1 second'
                    THEN 1 ELSE login_limits.attempts + 1 END,
                window_start = CASE WHEN login_limits.window_start <=
                    clock_timestamp() - :seconds * interval '1 second'
                    THEN clock_timestamp() ELSE login_limits.window_start END
            WHERE login_limits.attempts < :limit OR login_limits.window_start <=
                clock_timestamp() - :seconds * interval '1 second'
            RETURNING attempts
        """), {"bucket": token_hash(key), "limit": limit, "seconds": seconds})
        if accepted is None:
            return False
    return True
