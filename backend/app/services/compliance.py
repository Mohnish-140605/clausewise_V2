from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.compliance_assessment import (
    AssessmentEvidence,
    AssessmentRequirement,
    aggregate_outcomes,
    assess_requirement,
)
from app.core.errors import ApplicationError
from app.models.compliance import ComplianceAssessment, ComplianceAssessmentItem
from app.models.workflow import WorkflowRun
from app.repositories.company_evidence import CompanyEvidenceRepository
from app.repositories.tenders import TenderRepository
from app.schemas.compliance import (
    ComplianceAssessmentItemRead,
    ComplianceAssessmentRead,
    ComplianceAssessmentSummary,
    ComplianceEvidenceRead,
)
from app.services.requirement_versions import (
    RequirementVersionError,
    build_latest_approved_requirements,
)


class ComplianceAssessmentService:
    def __init__(self, session: Session, company_id: UUID, tender_id: UUID) -> None:
        self.session = session
        self.company_id = company_id
        self.tender_id = tender_id
        self.tenders = TenderRepository(session, company_id)

    def create(
        self,
        *,
        workflow_run_id: UUID | None = None,
    ) -> ComplianceAssessmentRead:
        if self.tenders.get(self.tender_id) is None:
            raise ApplicationError(
                404, "tender_not_found", "Not found", "Tender not found."
            )
        if workflow_run_id is not None:
            workflow = self.session.scalar(
                select(WorkflowRun).where(
                    WorkflowRun.id == workflow_run_id,
                    WorkflowRun.company_id == self.company_id,
                    WorkflowRun.tender_id == self.tender_id,
                )
            )
            if workflow is None:
                raise ApplicationError(
                    404,
                    "workflow_not_found",
                    "Not found",
                    "Workflow not found.",
                )
            existing = self.session.scalar(
                select(ComplianceAssessment).where(
                    ComplianceAssessment.company_id == self.company_id,
                    ComplianceAssessment.tender_id == self.tender_id,
                    ComplianceAssessment.workflow_run_id == workflow_run_id,
                )
            )
            if existing is not None:
                return self._detail(existing)
        try:
            requirements = build_latest_approved_requirements(
                self.tenders,
                self.tender_id,
            )
        except RequirementVersionError as exc:
            raise ApplicationError(
                409,
                "requirement_version_conflict",
                "Conflict",
                "The approved requirement history is inconsistent and cannot be assessed.",
            ) from exc
        if not requirements:
            raise ApplicationError(
                409,
                "no_approved_requirements",
                "Conflict",
                "Approve at least one tender requirement before starting an assessment.",
            )

        approved_evidence = self._approved_evidence(
            {item.approved.category for item in requirements}
        )
        assessment = ComplianceAssessment(
            company_id=self.company_id,
            tender_id=self.tender_id,
            workflow_run_id=workflow_run_id,
            outcome="insufficient_evidence",
            result_count=len(requirements),
        )
        self.session.add(assessment)
        try:
            self.session.flush()
        except IntegrityError:
            if workflow_run_id is None:
                raise
            self.session.rollback()
            existing = self.session.scalar(
                select(ComplianceAssessment).where(
                    ComplianceAssessment.company_id == self.company_id,
                    ComplianceAssessment.tender_id == self.tender_id,
                    ComplianceAssessment.workflow_run_id == workflow_run_id,
                )
            )
            if existing is None:
                raise
            return self._detail(existing)
        item_outcomes = []
        for ordinal, effective in enumerate(requirements):
            requirement = AssessmentRequirement(
                version_id=effective.approved.version_id,
                version_kind=effective.approved.version_kind,
                lineage_id=effective.approved.lineage_id,
                category=effective.approved.category,
                wording=effective.approved.wording,
                source_document=effective.source_document,
                source_page=effective.approved.source_page,
                source_wording=effective.source_wording,
                source_supported=effective.source_supported,
            )
            decision = assess_requirement(requirement, approved_evidence)
            item_outcomes.append(decision.outcome)
            evidence_snapshot = [
                _evidence_snapshot(item)
                for item in decision.evidence_considered
            ]
            self.session.add(
                ComplianceAssessmentItem(
                    company_id=self.company_id,
                    assessment_id=assessment.id,
                    ordinal=ordinal,
                    requirement_version_id=effective.approved.version_id,
                    requirement_version_kind=effective.approved.version_kind,
                    requirement_lineage_id=effective.approved.lineage_id,
                    category=effective.approved.category,
                    requirement_wording=effective.approved.wording,
                    requirement_source_document_id=effective.approved.source_document_id,
                    requirement_source_document=effective.source_document,
                    requirement_source_page=effective.approved.source_page,
                    requirement_source_wording=effective.source_wording,
                    source_support_status=(
                        "verified" if effective.source_supported else "insufficient"
                    ),
                    outcome=decision.outcome,
                    comparison=decision.comparison,
                    explanation=decision.explanation,
                    evidence_snapshot=evidence_snapshot,
                )
            )
        assessment.outcome = aggregate_outcomes(item_outcomes)
        self.session.commit()
        self.session.refresh(assessment)
        return self._detail(assessment)

    def list_assessments(self) -> list[ComplianceAssessmentSummary]:
        if self.tenders.get(self.tender_id) is None:
            raise ApplicationError(
                404, "tender_not_found", "Not found", "Tender not found."
            )
        assessments = self.session.scalars(
            select(ComplianceAssessment)
            .where(
                ComplianceAssessment.company_id == self.company_id,
                ComplianceAssessment.tender_id == self.tender_id,
            )
            .order_by(ComplianceAssessment.created_at.desc(), ComplianceAssessment.id.desc())
        )
        return [ComplianceAssessmentSummary.model_validate(item) for item in assessments]

    def get(self, assessment_id: UUID) -> ComplianceAssessmentRead:
        assessment = self.session.scalar(
            select(ComplianceAssessment).where(
                ComplianceAssessment.company_id == self.company_id,
                ComplianceAssessment.tender_id == self.tender_id,
                ComplianceAssessment.id == assessment_id,
            )
        )
        if assessment is None:
            raise ApplicationError(
                404,
                "assessment_not_found",
                "Not found",
                "Compliance assessment not found.",
            )
        return self._detail(assessment)

    def _approved_evidence(
        self,
        requirement_categories: set[str],
    ) -> list[AssessmentEvidence]:
        evidence_repo = CompanyEvidenceRepository(self.session, self.company_id)
        evidence: list[AssessmentEvidence] = []
        for item, filename in evidence_repo.list_evidence(review_status="approved"):
            if item.category not in requirement_categories:
                continue
            value = item.reviewed_value or item.extracted_value
            if " ".join(value.split()) not in " ".join(item.source_wording.split()):
                raise ApplicationError(
                    409,
                    "unsupported_approved_evidence",
                    "Source support required",
                    "An approved evidence value for a relevant requirement is not contained "
                    "in its validated source wording. Correct it through human review before "
                    "running compliance.",
                )
            evidence.append(
                AssessmentEvidence(
                    id=item.id,
                    category=item.category,
                    value=value,
                    financial_year=item.financial_year,
                    validity_period=item.validity_period,
                    source_wording=item.source_wording,
                    source_document=filename,
                    source_page=item.source_page,
                    extraction_status=(
                        "explicit" if item.extraction_status == "explicit" else "uncertain"
                    ),
                )
            )
        return evidence

    def _detail(self, assessment: ComplianceAssessment) -> ComplianceAssessmentRead:
        items = self.session.scalars(
            select(ComplianceAssessmentItem)
            .where(
                ComplianceAssessmentItem.company_id == self.company_id,
                ComplianceAssessmentItem.assessment_id == assessment.id,
            )
            .order_by(ComplianceAssessmentItem.ordinal)
        )
        results = [
            ComplianceAssessmentItemRead(
                id=item.id,
                ordinal=item.ordinal,
                requirement_version_id=item.requirement_version_id,
                requirement_version_kind=item.requirement_version_kind,
                requirement_lineage_id=item.requirement_lineage_id,
                category=item.category,
                requirement_wording=item.requirement_wording,
                requirement_source_document=item.requirement_source_document,
                requirement_source_page=item.requirement_source_page,
                requirement_source_wording=item.requirement_source_wording,
                source_support_status=item.source_support_status,
                outcome=item.outcome,
                comparison=item.comparison,
                explanation=item.explanation,
                evidence_considered=[
                    ComplianceEvidenceRead.model_validate(item_snapshot)
                    for item_snapshot in item.evidence_snapshot
                ],
            )
            for item in items
        ]
        return ComplianceAssessmentRead(
            id=assessment.id,
            company_id=assessment.company_id,
            tender_id=assessment.tender_id,
            outcome=assessment.outcome,
            result_count=assessment.result_count,
            created_at=assessment.created_at,
            results=results,
        )


def _evidence_snapshot(item: AssessmentEvidence) -> dict[str, Any]:
    return {
        "evidence_id": str(item.id),
        "category": item.category,
        "value": item.value,
        "financial_year": item.financial_year,
        "validity_period": item.validity_period,
        "source_wording": item.source_wording,
        "source_document": item.source_document,
        "source_page": item.source_page,
        "extraction_status": item.extraction_status,
    }
