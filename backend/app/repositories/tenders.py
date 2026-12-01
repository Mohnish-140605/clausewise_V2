from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.models.tender import (
    Tender,
    TenderAnalysisRun,
    TenderDocument,
    TenderRequirement,
    TenderRequirementChange,
)


class TenderRepository:
    def __init__(self, session: Session, company_id: UUID) -> None:
        self.session = session
        self.company_id = company_id

    def list_tenders(self) -> list[Tender]:
        statement = (
            select(Tender)
            .where(Tender.company_id == self.company_id)
            .order_by(Tender.updated_at.desc(), Tender.id)
        )
        return list(self.session.scalars(statement))

    def get(self, tender_id: UUID) -> Tender | None:
        return self.session.scalar(
            select(Tender).where(
                Tender.company_id == self.company_id,
                Tender.id == tender_id,
            )
        )

    def add(self, tender: Tender) -> Tender:
        self.session.add(tender)
        self.session.flush()
        return tender

    def list_documents(self, tender_id: UUID) -> list[TenderDocument]:
        statement = (
            select(TenderDocument)
            .where(
                TenderDocument.company_id == self.company_id,
                TenderDocument.tender_id == tender_id,
            )
            .order_by(TenderDocument.sequence_number, TenderDocument.created_at, TenderDocument.id)
        )
        return list(self.session.scalars(statement))

    def next_corrigendum_sequence(self, tender_id: UUID) -> int:
        latest_sequence = self.session.scalar(
            select(func.max(TenderDocument.sequence_number)).where(
                TenderDocument.company_id == self.company_id,
                TenderDocument.tender_id == tender_id,
                TenderDocument.document_kind == "corrigendum",
            )
        )
        return (latest_sequence or 0) + 1

    def get_document(self, tender_id: UUID, document_id: UUID) -> TenderDocument | None:
        return self.session.scalar(
            select(TenderDocument).where(
                TenderDocument.company_id == self.company_id,
                TenderDocument.tender_id == tender_id,
                TenderDocument.id == document_id,
            )
        )

    def get_document_by_tender(self, tender_id: UUID) -> TenderDocument | None:
        return self.session.scalar(
            select(TenderDocument).where(
                TenderDocument.company_id == self.company_id,
                TenderDocument.tender_id == tender_id,
                TenderDocument.document_kind == "original",
            )
        )

    def latest_analysis(self, document_id: UUID) -> TenderAnalysisRun | None:
        statement = (
            select(TenderAnalysisRun)
            .where(
                TenderAnalysisRun.company_id == self.company_id,
                TenderAnalysisRun.document_id == document_id,
            )
            .order_by(TenderAnalysisRun.created_at.desc(), TenderAnalysisRun.id.desc())
            .limit(1)
        )
        return self.session.scalar(statement)

    def latest_requirements(
        self, tender_id: UUID, *, approved_only: bool = False
    ) -> list[tuple[TenderRequirement, str]]:
        document = self.get_document_by_tender(tender_id)
        if document is None:
            return []
        latest = self.latest_analysis(document.id)
        if latest is None:
            return []
        statement = (
            select(TenderRequirement, TenderDocument.original_filename)
            .join(
                TenderDocument,
                (TenderDocument.id == TenderRequirement.document_id)
                & (TenderDocument.company_id == TenderRequirement.company_id),
            )
            .where(
                TenderRequirement.company_id == self.company_id,
                TenderRequirement.tender_id == tender_id,
                TenderRequirement.analysis_run_id == latest.id,
            )
            .order_by(
                TenderRequirement.source_page,
                TenderRequirement.category,
                TenderRequirement.id,
            )
        )
        if approved_only:
            statement = statement.where(TenderRequirement.review_status == "approved")
        return list(self.session.execute(statement))

    def latest_corrigendum_changes(
        self,
        tender_id: UUID,
        document_id: UUID,
    ) -> list[TenderRequirementChange]:
        document = self.get_document(tender_id, document_id)
        if document is None or document.document_kind != "corrigendum":
            return []
        latest = self.latest_analysis(document.id)
        if latest is None:
            return []
        statement = (
            select(TenderRequirementChange)
            .where(
                TenderRequirementChange.company_id == self.company_id,
                TenderRequirementChange.tender_id == tender_id,
                TenderRequirementChange.corrigendum_document_id == document_id,
                TenderRequirementChange.analysis_run_id == latest.id,
            )
            .order_by(
                TenderRequirementChange.source_page,
                TenderRequirementChange.category,
                TenderRequirementChange.id,
            )
        )
        return list(self.session.scalars(statement))

    def get_latest_corrigendum_change(
        self,
        tender_id: UUID,
        document_id: UUID,
        change_id: UUID,
    ) -> TenderRequirementChange | None:
        change = self.session.scalar(
            select(TenderRequirementChange).where(
                TenderRequirementChange.company_id == self.company_id,
                TenderRequirementChange.tender_id == tender_id,
                TenderRequirementChange.corrigendum_document_id == document_id,
                TenderRequirementChange.id == change_id,
            )
        )
        if change is None:
            return None
        document = self.get_document(tender_id, document_id)
        if document is None or document.document_kind != "corrigendum":
            return None
        latest = self.latest_analysis(document_id)
        if latest is None or change.analysis_run_id != latest.id:
            return None
        return change

    def approved_requirement_changes(
        self, tender_id: UUID
    ) -> list[tuple[TenderRequirementChange, int, str]]:
        corrigendum = aliased(TenderDocument)
        statement = (
            select(
                TenderRequirementChange,
                corrigendum.sequence_number,
                corrigendum.original_filename,
            )
            .join(
                corrigendum,
                (corrigendum.id == TenderRequirementChange.corrigendum_document_id)
                & (corrigendum.company_id == TenderRequirementChange.company_id),
            )
            .where(
                TenderRequirementChange.company_id == self.company_id,
                TenderRequirementChange.tender_id == tender_id,
                TenderRequirementChange.review_status == "approved",
            )
            .order_by(
                corrigendum.sequence_number,
                TenderRequirementChange.created_at,
                TenderRequirementChange.id,
            )
        )
        return list(self.session.execute(statement))

    def requirement_change_history(
        self, tender_id: UUID
    ) -> list[tuple[TenderRequirementChange, str, str | None, int]]:
        corrigendum = aliased(TenderDocument)
        original_source = aliased(TenderDocument)
        statement = (
            select(
                TenderRequirementChange,
                corrigendum.original_filename,
                original_source.original_filename,
                corrigendum.sequence_number,
            )
            .join(
                corrigendum,
                (corrigendum.id == TenderRequirementChange.corrigendum_document_id)
                & (corrigendum.company_id == TenderRequirementChange.company_id),
            )
            .outerjoin(
                original_source,
                (original_source.id == TenderRequirementChange.original_source_document_id)
                & (original_source.company_id == TenderRequirementChange.company_id),
            )
            .where(
                TenderRequirementChange.company_id == self.company_id,
                TenderRequirementChange.tender_id == tender_id,
            )
            .order_by(
                corrigendum.sequence_number,
                TenderRequirementChange.created_at,
                TenderRequirementChange.id,
            )
        )
        return list(self.session.execute(statement))

    def unresolved_prior_corrigendum(
        self, tender_id: UUID, sequence_number: int
    ) -> TenderDocument | None:
        prior_documents = self.session.scalars(
            select(TenderDocument)
            .where(
                TenderDocument.company_id == self.company_id,
                TenderDocument.tender_id == tender_id,
                TenderDocument.document_kind == "corrigendum",
                TenderDocument.sequence_number < sequence_number,
            )
            .order_by(TenderDocument.sequence_number)
        )
        for document in prior_documents:
            latest = self.latest_analysis(document.id)
            if document.extraction_status != "completed" or latest is None or latest.status != "completed":
                return document
            pending_change = self.session.scalar(
                select(TenderRequirementChange.id)
                .where(
                    TenderRequirementChange.company_id == self.company_id,
                    TenderRequirementChange.tender_id == tender_id,
                    TenderRequirementChange.corrigendum_document_id == document.id,
                    TenderRequirementChange.analysis_run_id == latest.id,
                    TenderRequirementChange.review_status == "pending",
                )
                .limit(1)
            )
            if pending_change is not None:
                return document
            if not self.latest_corrigendum_changes(tender_id, document.id) and (
                latest.no_change_reviewed_at is None
            ):
                return document
        return None

    def get_latest_requirement(
        self, tender_id: UUID, requirement_id: UUID
    ) -> TenderRequirement | None:
        document = self.get_document_by_tender(tender_id)
        if document is None:
            return None
        latest = self.latest_analysis(document.id)
        if latest is None:
            return None
        return self.session.scalar(
            select(TenderRequirement).where(
                TenderRequirement.company_id == self.company_id,
                TenderRequirement.tender_id == tender_id,
                TenderRequirement.analysis_run_id == latest.id,
                TenderRequirement.id == requirement_id,
            )
        )
