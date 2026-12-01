from dataclasses import dataclass
from uuid import UUID

from app.agents.corrigendum_analysis import (
    ApprovedRequirement,
    source_text_supports_requirement,
)
from app.models.tender import TenderRequirementChange
from app.repositories.tenders import TenderRepository


@dataclass(frozen=True)
class EffectiveRequirement:
    approved: ApprovedRequirement
    source_document: str
    source_wording: str
    source_supported: bool
    version_number: int
    last_change_type: str | None


class RequirementVersionError(ValueError):
    pass


def build_latest_approved_requirements(
    repository: TenderRepository,
    tender_id: UUID,
) -> list[EffectiveRequirement]:
    latest: dict[UUID, EffectiveRequirement | None] = {}
    for requirement, source_document in repository.latest_requirements(
        tender_id,
        approved_only=True,
    ):
        latest[requirement.id] = EffectiveRequirement(
            approved=ApprovedRequirement(
                version_id=requirement.id,
                version_kind="requirement",
                lineage_id=requirement.id,
                category=requirement.category,
                wording=requirement.reviewed_wording or requirement.original_wording,
                source_document_id=requirement.document_id,
                source_page=requirement.source_page,
            ),
            source_document=source_document,
            source_wording=requirement.original_wording,
            source_supported=source_text_supports_requirement(
                requirement.reviewed_wording or requirement.original_wording,
                requirement.original_wording,
            ),
            version_number=1,
            last_change_type=None,
        )

    approved_changes = repository.approved_requirement_changes(tender_id)
    unsupported_change_ids: set[UUID] = set()
    for change, _, source_document in approved_changes:
        current = latest.get(change.lineage_id)
        if (
            change.correction_of_change_id is not None
            and change.correction_of_change_id not in unsupported_change_ids
        ):
            raise RequirementVersionError(
                "An approved correction does not reference an unsupported approved change."
            )
        if change.change_type == "added":
            if change.lineage_id in latest:
                raise RequirementVersionError(
                    "An approved addition reused an existing requirement lineage."
                )
            effective = _effective_from_change(
                change,
                source_document,
                version_number=1,
            )
            if not effective.source_supported:
                unsupported_change_ids.add(change.id)
                continue
            latest[change.lineage_id] = effective
            continue

        if current is None or not _is_baseline(change, current.approved):
            if (
                change.baseline_change_id is not None
                and change.baseline_change_id in unsupported_change_ids
            ):
                unsupported_change_ids.add(change.id)
                continue
            raise RequirementVersionError(
                "An approved amendment does not follow the latest approved requirement version."
            )
        if not current.source_supported:
            unsupported_change_ids.add(change.id)
            continue
        if change.change_type == "removed":
            latest[change.lineage_id] = None
        else:
            effective = _effective_from_change(
                change,
                source_document,
                version_number=current.version_number + 1,
            )
            if not effective.source_supported:
                unsupported_change_ids.add(change.id)
                continue
            latest[change.lineage_id] = effective

    return sorted(
        (
            item
            for item in latest.values()
            if item is not None and item.source_supported
        ),
        key=lambda item: (
            item.approved.category,
            item.approved.source_page,
            str(item.approved.lineage_id),
        ),
    )


def ensure_change_applies_to_latest(
    change: TenderRequirementChange,
    latest_requirements: list[EffectiveRequirement],
) -> None:
    current_by_lineage = {
        item.approved.lineage_id: item for item in latest_requirements
    }
    current = current_by_lineage.get(change.lineage_id)
    if change.change_type == "added":
        if current is not None:
            raise RequirementVersionError(
                "This added requirement conflicts with an already approved requirement."
            )
        return
    if current is not None and not current.source_supported:
            raise RequirementVersionError(
                "The current approved requirement is not fully supported by its cited source."
            )
    if current is None or not _is_baseline(change, current.approved):
        raise RequirementVersionError(
            "This change was based on an outdated requirement version. Reprocess the corrigendum."
        )


def _is_baseline(
    change: TenderRequirementChange,
    current: ApprovedRequirement,
) -> bool:
    if current.version_kind == "requirement":
        return change.baseline_requirement_id == current.version_id
    return change.baseline_change_id == current.version_id


def _effective_from_change(
    change: TenderRequirementChange,
    source_document: str,
    *,
    version_number: int,
) -> EffectiveRequirement:
    wording = change.reviewed_wording or change.amended_wording
    if wording is None:
        raise RequirementVersionError(
            "An approved active change is missing its amended requirement wording."
        )
    return EffectiveRequirement(
        approved=ApprovedRequirement(
            version_id=change.id,
            version_kind="change",
            lineage_id=change.lineage_id,
            category=change.category,
            wording=wording,
            source_document_id=change.corrigendum_document_id,
            source_page=change.source_page,
        ),
        source_document=source_document,
        source_wording=change.source_wording,
        source_supported=source_text_supports_requirement(
            wording,
            change.source_wording,
        ),
        version_number=version_number,
        last_change_type=change.change_type,
    )
