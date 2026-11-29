from collections.abc import Callable

from alembic import command
from sqlalchemy import create_engine, inspect

from reglens_core.testing import alembic_config


def test_models_match_migrations(db_url: str) -> None:
    """Fails if someone changes a model without writing a migration."""
    command.check(alembic_config(db_url))


def test_downgrade_then_upgrade_roundtrip(make_db: Callable[[], str]) -> None:
    url = make_db()
    cfg = alembic_config(url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")

    eng = create_engine(url)
    try:
        assert set(inspect(eng).get_table_names()) == {"alembic_version"}
        command.upgrade(cfg, "head")
        assert "paragraphs" in inspect(eng).get_table_names()
    finally:
        eng.dispose()
