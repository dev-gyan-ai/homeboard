from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from tests.conftest import alembic_config


def _has_trgm(settings: Settings) -> bool:
    engine = create_engine(settings.sync_database_url, poolclass=NullPool)
    with engine.connect() as conn:
        found = conn.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm'")).first()
    engine.dispose()
    return found is not None


def test_single_head() -> None:
    assert len(ScriptDirectory.from_config(alembic_config()).get_heads()) == 1


def test_upgrade_downgrade_upgrade(test_settings: Settings) -> None:
    cfg = alembic_config()
    command.upgrade(cfg, "head")
    assert _has_trgm(test_settings)
    command.downgrade(cfg, "base")
    assert not _has_trgm(test_settings)
    command.upgrade(cfg, "head")
    assert _has_trgm(test_settings)
