from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings
from sqlalchemy import URL


class Settings(BaseSettings):
    postgres_host: str = Field(default="localhost", min_length=1)
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = Field(default="resolveai", min_length=1)
    postgres_user: str = Field(default="resolveai", min_length=1)
    postgres_password: SecretStr = Field(min_length=1)

    auth_origin: str = "https://localhost"
    auth_local_http: bool = False
    auth_organization: str = "resolveai-demo"

    gemini_api_key: SecretStr | None = None
    gemini_generation_model: str = 'gemini-3.1-flash-lite'
    gemini_embedding_model: str = 'gemini-embedding-2'
    gemini_embedding_dimensions: int = Field(default=768, ge=768, le=768)

    phase3_investigation_enabled: bool = False
    synthetic_semantic_intake_enabled: bool = False
    unfamiliar_service_diagnostics_enabled: bool = False
    synthetic_knowledge_learning_enabled: bool = False
    worker_paused: bool = False
    demo_clarification_enabled: bool = False
    worker_poll_seconds: float = Field(default=2, ge=0.1, le=10)

    @model_validator(mode="after")
    def validate_auth_origin(self):
        origin = urlsplit(self.auth_origin)
        if (not origin.hostname or origin.username or origin.password or
                self.auth_origin != f"{origin.scheme}://{origin.netloc}"):
            raise ValueError("AUTH_ORIGIN must be a bare origin")
        if origin.scheme == "https":
            return self
        if (self.auth_local_http and origin.scheme == "http" and
                origin.hostname in {"localhost", "127.0.0.1", "::1"}):
            return self
        raise ValueError("AUTH_ORIGIN must use HTTPS or explicitly enabled loopback HTTP")

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )
