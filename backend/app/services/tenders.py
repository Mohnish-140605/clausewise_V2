from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import ApplicationError
from app.models.company import Company
from app.models.tender import Tender
from app.repositories.tenders import TenderRepository
from app.models.tender import TenderRequirement
from app.schemas.tender import (
    TenderCreate,
    TenderRequirementEdit,
    TenderRequirementReview,
    TenderUpdate,
)


class TenderService:
    def __init__(self, session: Session, company_id: UUID) -> None:
        self.session = session
        self.company_id = company_id
        self.repository = TenderRepository(session, company_id)

    def list_tenders(self) -> list[Tender]:
        return self.repository.list_tenders()

    def get_tender(self, tender_id: UUID) -> Tender:
        tender = self.repository.get(tender_id)
        if tender is None:
            raise ApplicationError(404, "tender_not_found", "Not found", "Tender not found.")
        return tender

    def create_tender(self, data: TenderCreate) -> Tender:
        if self.session.get(Company, self.company_id) is None:
            raise ApplicationError(404, "company_not_found", "Not found", "Company not found.")
        tender = Tender(company_id=self.company_id, **data.model_dump())
        return self.repository.add(tender)

    def update_tender(self, tender_id: UUID, data: TenderUpdate) -> Tender:
        tender = self.get_tender(tender_id)
        for field, value in data.model_dump(exclude_unset=True, exclude_none=True).items():
            setattr(tender, field, value)
        self.session.flush()
        return tender

    def edit_requirement(
        self,
        tender_id: UUID,
        requirement_id: UUID,
        data: TenderRequirementEdit,
    ) -> TenderRequirement:
        requirement = self._get_pending_requirement(tender_id, requirement_id)
        requirement.reviewed_wording = data.reviewed_wording
        self.session.flush()
        return requirement

    def review_requirement(
        self,
        tender_id: UUID,
        requirement_id: UUID,
        data: TenderRequirementReview,
    ) -> TenderRequirement:
        requirement = self._get_pending_requirement(tender_id, requirement_id)
        requirement.review_status = data.decision
        requirement.reviewed_at = datetime.now(UTC)
        self.session.flush()
        return requirement

    def _get_pending_requirement(
        self, tender_id: UUID, requirement_id: UUID
    ) -> TenderRequirement:
        requirement = self.repository.get_latest_requirement(tender_id, requirement_id)
        if requirement is None:
            raise ApplicationError(
                404,
                "tender_requirement_not_found",
                "Not found",
                "Tender requirement not found.",
            )
        if requirement.review_status != "pending":
            raise ApplicationError(
                409,
                "tender_requirement_already_reviewed",
                "Conflict",
                "Only pending requirements can be edited or reviewed.",
            )
        return requirement
