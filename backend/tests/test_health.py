from unittest.mock import Mock
from uuid import UUID

from fastapi.testclient import TestClient
import pytest
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError

from app.main import create_app
from app.settings import Settings


@pytest.fixture
def client_and_probe():
    with TestClient(create_app(Settings(postgres_password="test-only"))) as client:
        probe = Mock()
        client.app.state.database = probe
        yield client, probe


def test_health_does_not_require_database(client_and_probe):
    client, probe = client_and_probe
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["cache-control"] == "no-store"
    UUID(response.headers["x-request-id"])
    probe.is_ready.assert_not_called()


@pytest.mark.parametrize(("ready", "status", "body"), [
    (True, 200, "ready"),
    (False, 503, "unavailable"),
])
def test_readiness_contract(client_and_probe, ready, status, body):
    client, probe = client_and_probe
    probe.is_ready.return_value = ready
    response = client.get("/api/v1/ready")
    assert response.status_code == status
    assert response.json() == {"status": body}


def test_database_errors_are_sanitized(client_and_probe, caplog):
    client, probe = client_and_probe
    probe.is_ready.side_effect = OperationalError(None, None, Exception("private detail"))
    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
    assert "private detail" not in caplog.text


def test_password_is_required_and_special_characters_are_preserved(monkeypatch):
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    with pytest.raises(ValidationError):
        Settings()
    settings = Settings(postgres_password="x@:/%#")
    assert settings.database_url.password == "x@:/%#"
    assert "x@:/%#" not in str(settings.database_url)
