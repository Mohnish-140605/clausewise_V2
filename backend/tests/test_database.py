from sqlalchemy import inspect, text

from app.db.session import create_database_engine


def test_sqlite_engine_enables_foreign_keys(tmp_path) -> None:
    engine = create_database_engine(f"sqlite:///{tmp_path / 'foreign-keys.db'}")
    with engine.connect() as connection:
        assert connection.scalar(text("PRAGMA foreign_keys")) == 1
    engine.dispose()


def test_initial_schema_contains_company_and_job_tables(session_factory) -> None:
    engine = session_factory.kw["bind"]
    tables = inspect(engine).get_table_names()
    assert "companies" in tables
    assert "jobs" in tables
