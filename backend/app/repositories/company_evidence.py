from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.company_evidence import CompanyDocument, CompanyEvidence, CompanyEvidenceRun


class CompanyEvidenceRepository:
    def __init__(self, session: Session, company_id: UUID) -> None:
        self.session = session
        self.company_id = company_id

    def list_documents(self) -> list[CompanyDocument]:
        statement = (
            select(CompanyDocument)
            .where(CompanyDocument.company_id == self.company_id)
            .order_by(CompanyDocument.created_at.desc(), CompanyDocument.id)
        )
        return list(self.session.scalars(statement))

    def get_document(self, document_id: UUID) -> CompanyDocument | None:
        return self.session.scalar(
            select(CompanyDocument).where(
                CompanyDocument.company_id == self.company_id,
                CompanyDocument.id == document_id,
            )
        )

    def latest_run(self, document_id: UUID) -> CompanyEvidenceRun | None:
        return self.session.scalar(
            select(CompanyEvidenceRun)
            .where(
                CompanyEvidenceRun.company_id == self.company_id,
                CompanyEvidenceRun.document_id == document_id,
            )
            .order_by(CompanyEvidenceRun.created_at.desc(), CompanyEvidenceRun.id.desc())
            .limit(1)
        )

    def list_evidence(
        self,
        *,
        document_id: UUID | None = None,
        review_status: str | None = None,
    ) -> list[tuple[CompanyEvidence, str]]:
        statement = (
            select(CompanyEvidence, CompanyDocument.original_filename)
            .join(
                CompanyDocument,
                (CompanyDocument.company_id == CompanyEvidence.company_id)
                & (CompanyDocument.id == CompanyEvidence.document_id),
            )
            .where(CompanyEvidence.company_id == self.company_id)
            .order_by(
                CompanyEvidence.created_at.desc(),
                CompanyEvidence.source_page,
                CompanyEvidence.id,
            )
        )
        if document_id is not None:
            statement = statement.where(CompanyEvidence.document_id == document_id)
        if review_status is not None:
            statement = statement.where(CompanyEvidence.review_status == review_status)
        return list(self.session.execute(statement))

    def get_evidence(self, evidence_id: UUID) -> CompanyEvidence | None:
        return self.session.scalar(
            select(CompanyEvidence).where(
                CompanyEvidence.company_id == self.company_id,
                CompanyEvidence.id == evidence_id,
            )
        )
