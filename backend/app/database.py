from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, text

from app.settings import Settings


def make_engine(settings: Settings) -> Engine:
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_timeout=2,
        connect_args={"connect_timeout": 2, "options": "-c statement_timeout=2000"},
    )


class DatabaseReadiness:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        self.expected_heads = set(ScriptDirectory.from_config(config).get_heads())

    def is_ready(self) -> bool:
        with self.engine.connect() as connection:
            current_heads = set(MigrationContext.configure(connection).get_current_heads())
            if current_heads != self.expected_heads:
                return False
            return bool(connection.scalar(text(
                "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')"
            )))
