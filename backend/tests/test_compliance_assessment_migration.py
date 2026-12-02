from datetime import UTC, datetime
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import BACKEND_DIR, settings
from app.db.base import Base
from app.db.session import create_database_engine
from app.models import (
    Company,
    ComplianceAssessment,
    ComplianceAssessmentItem,
    Tender,
    TenderDocument,
)


def test_sqlite_migration_preserves_compliance_assessment_items(
    tmp_path,
    monkeypatch,
) -> None:
    database_url = f"sqlite:///{tmp_path / 'migration.db'}"
    monkeypatch.setattr(settings, "database_url", database_url)
    engine = create_database_engine(database_url)
    Base.metadata.create_all(engine)
    Base.metadata.drop_all(
        engine,
        tables=[
            Base.metadata.tables[name]
            for name in ("auth_sessions", "company_memberships", "auth_challenges", "users")
        ],
    )

    company_id = uuid4()
    tender_id = uuid4()
    document_id = uuid4()
    assessment_id = uuid4()
    item_id = uuid4()
    wording = "Minimum annual turnover shall be INR 1 crore."
    evidence_snapshot = [{"value": "Annual turnover INR 75 lakh"}]
    created_at = datetime(2026, 11, 30, tzinfo=UTC)

    with Session(engine) as session:
        session.add_all(
            [
                Company(id=company_id, name="Migration test company"),
                Tender(
                    id=tender_id,
                    company_id=company_id,
                    title="Migration test tender",
                ),
                TenderDocument(
                    id=document_id,
                    company_id=company_id,
                    tender_id=tender_id,
                    document_kind="original",
                    sequence_number=0,
                    original_filename="tender.pdf",
                    storage_key=f"{company_id}/tender.pdf",
                    sha256="a" * 64,
                    size_bytes=1,
                    content_type="application/pdf",
                    extraction_status="completed",
                    page_count=1,
                ),
            ]
        )
        session.flush()
        session.add(
            ComplianceAssessment(
                id=assessment_id,
                company_id=company_id,
                tender_id=tender_id,
                outcome="requires_review",
                result_count=1,
                created_at=created_at,
            )
        )
        session.flush()
        session.add(
            ComplianceAssessmentItem(
                id=item_id,
                company_id=company_id,
                assessment_id=assessment_id,
                ordinal=0,
                requirement_version_id=uuid4(),
                requirement_version_kind="requirement",
                requirement_lineage_id=uuid4(),
                category="financial",
                requirement_wording=wording,
                requirement_source_document_id=document_id,
                requirement_source_document="tender.pdf",
                requirement_source_page=1,
                requirement_source_wording=wording,
                source_support_status="verified",
                outcome="requires_review",
                comparison="Evidence requires review.",
                explanation="Migration preservation test snapshot.",
                evidence_snapshot=evidence_snapshot,
            )
        )
        session.commit()

    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE alembic_version "
            "(version_num VARCHAR(32) NOT NULL PRIMARY KEY)"
        )
        connection.execute(
            text("INSERT INTO alembic_version (version_num) VALUES (:revision)"),
            {"revision": "4b8c2f61a930"},
        )
    engine.dispose()

    alembic_config = Config(str(BACKEND_DIR / "alembic.ini"))
    command.upgrade(alembic_config, "head")

    migrated_engine = create_database_engine(database_url)
    with migrated_engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        assert connection.exec_driver_sql(
            "SELECT version_num FROM alembic_version"
        ).scalar_one() == "9c4f1e2a7b11"

    with Session(migrated_engine) as session:
        assessment = session.get(ComplianceAssessment, assessment_id)
        item = session.get(ComplianceAssessmentItem, item_id)
        assert assessment is not None
        assert item is not None
        assert (assessment.outcome, assessment.result_count, assessment.created_at) == (
            "requires_review",
            1,
            created_at.replace(tzinfo=None),
        )
        assert (
            item.assessment_id,
            item.requirement_wording,
            item.evidence_snapshot,
        ) == (assessment_id, wording, evidence_snapshot)

    migrated_engine.dispose()
