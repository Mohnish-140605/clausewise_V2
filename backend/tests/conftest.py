from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.db.base import Base
from app.db.session import create_database_engine
from app.main import create_app


@pytest.fixture
def session_factory(tmp_path) -> Generator[sessionmaker[Session], None, None]:
    database_path = tmp_path / "test.db"
    engine = create_database_engine(f"sqlite:///{database_path}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)
    yield factory
    engine.dispose()


@pytest.fixture
def client(
    session_factory: sessionmaker[Session],
    tmp_path,
) -> Generator[TestClient, None, None]:
    app = create_app(
        session_factory,
        app_settings=settings.model_copy(
            update={
                "tender_llm_provider": "rule_based",
                "tender_document_storage_dir": tmp_path / "tender-documents",
                "company_document_storage_dir": tmp_path / "company-documents",
                "workflow_checkpoint_db_path": tmp_path / "workflow-checkpoints.sqlite",
            }
        ),
    )
    with TestClient(app) as test_client:
        yield test_client
