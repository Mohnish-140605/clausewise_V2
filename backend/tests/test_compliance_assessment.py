from uuid import uuid4
from typing import Literal

import pytest

from app.agents.compliance_assessment import (
    AssessmentOutcome,
    AssessmentEvidence,
    AssessmentRequirement,
    aggregate_outcomes,
    assess_requirement,
)


def requirement(
    *,
    category: str = "financial",
    wording: str = "Minimum annual turnover shall be INR 1 crore.",
    source_supported: bool = True,
) -> AssessmentRequirement:
    return AssessmentRequirement(
        version_id=uuid4(),
        version_kind="requirement",
        lineage_id=uuid4(),
        category=category,
        wording=wording,
        source_document="tender.pdf",
        source_page=2,
        source_wording=wording,
        source_supported=source_supported,
    )


def evidence(
    value: str,
    *,
    category: str = "financial",
    extraction_status: Literal["explicit", "uncertain"] = "explicit",
    source_wording: str | None = None,
) -> AssessmentEvidence:
    return AssessmentEvidence(
        id=uuid4(),
        category=category,
        value=value,
        financial_year="2024-25" if category == "financial" else None,
        validity_period=None,
        source_wording=source_wording or value,
        source_document="company.pdf",
        source_page=1,
        extraction_status=extraction_status,
    )


@pytest.mark.parametrize(
    ("outcomes", "expected"),
    [
        (["compliant"], "compliant"),
        (["compliant", "insufficient_evidence"], "partially_compliant"),
        (["partially_compliant"], "partially_compliant"),
        (["non_compliant", "requires_review"], "requires_review"),
        (["requires_review"], "requires_review"),
        (["insufficient_evidence"], "insufficient_evidence"),
    ],
)
def test_aggregate_outcomes(
    outcomes: list[AssessmentOutcome], expected: AssessmentOutcome
) -> None:
    assert aggregate_outcomes(outcomes) == expected


def test_financial_threshold_uses_deterministic_inr_comparison() -> None:
    result = assess_requirement(requirement(), [evidence("Annual turnover INR 75 lakh")])

    assert result.outcome == "non_compliant"
    assert "75 lakh" in result.comparison
    assert result.evidence_considered[0].source_page == 1


def test_financial_requirement_can_be_compliant() -> None:
    result = assess_requirement(requirement(), [evidence("Annual turnover INR 1.2 crore")])

    assert result.outcome == "compliant"


def test_table_header_context_allows_three_year_turnover_comparison() -> None:
    wording = (
        "Minimum annual turnover of INR 1 crore during the previous three financial years."
    )
    page_excerpts = [
        "Financial year Annual turnover FY 2024–25 INR 75 lakh",
        (
            "Financial year Annual turnover FY 2024–25 INR 75 lakh "
            "FY 2023–24 INR 68 lakh"
        ),
        (
            "Financial year Annual turnover FY 2024–25 INR 75 lakh "
            "FY 2023–24 INR 68 lakh FY 2022–23 INR 61 lakh"
        ),
    ]
    values = [
        ("INR 75 lakh", "FY 2024–25"),
        ("INR 68 lakh", "FY 2023–24"),
        ("INR 61 lakh", "FY 2022–23"),
    ]
    evidence_items = [
        AssessmentEvidence(
            id=uuid4(),
            category="financial",
            value=value,
            financial_year=financial_year,
            validity_period=None,
            source_wording=source_wording,
            source_document="company.pdf",
            source_page=1,
            extraction_status="explicit",
        )
        for (value, financial_year), source_wording in zip(
            values,
            page_excerpts,
            strict=True,
        )
    ]

    result = assess_requirement(requirement(wording=wording), evidence_items)

    assert result.outcome == "non_compliant"
    assert len(result.evidence_considered) == 3
    assert all("Annual turnover" in item.source_wording for item in result.evidence_considered)


def test_unrelated_financial_amount_does_not_count_as_turnover() -> None:
    result = assess_requirement(
        requirement(),
        [
            evidence(
                "INR 2 crore",
                source_wording="Total assets INR 2 crore",
            )
        ],
    )

    assert result.outcome == "requires_review"
    assert result.comparison == "The financial rule or currency is ambiguous."


def test_missing_approved_evidence_is_insufficient_not_non_compliant() -> None:
    result = assess_requirement(requirement(), [])

    assert result.outcome == "insufficient_evidence"


def test_partial_experience_evidence_is_partial() -> None:
    req = requirement(
        category="experience",
        wording="The company must have at least 5 years of business experience.",
    )
    result = assess_requirement(
        req,
        [evidence("Company has 3 years of business experience.", category="experience")],
    )

    assert result.outcome == "partially_compliant"


def test_unsupported_source_requires_review_without_using_evidence() -> None:
    result = assess_requirement(
        requirement(source_supported=False),
        [evidence("Annual turnover INR 75 lakh")],
    )

    assert result.outcome == "requires_review"
    assert result.evidence_considered == ()
    assert "page 2" in result.comparison


def test_uncertain_or_conflicting_evidence_requires_review() -> None:
    uncertain = assess_requirement(
        requirement(),
        [evidence("Annual turnover INR 75 lakh", extraction_status="uncertain")],
    )
    conflict = assess_requirement(
        requirement(),
        [
            evidence("Annual turnover INR 75 lakh", source_wording="FY 2024-25 INR 75 lakh"),
            evidence("Annual turnover INR 1.1 crore", source_wording="FY 2024-25 INR 1.1 crore"),
        ],
    )

    assert uncertain.outcome == "requires_review"
    assert conflict.outcome == "requires_review"
