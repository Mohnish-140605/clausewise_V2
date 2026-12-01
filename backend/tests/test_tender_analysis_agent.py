from uuid import uuid4

from app.agents.tender_analysis import CATEGORY_LABELS, TenderAnalysisAgent


def test_agent_extracts_source_wording_with_one_based_page_references() -> None:
    agent = TenderAnalysisAgent()
    source_document_id = uuid4()
    candidates, findings = agent.analyze(
        [
            "Eligibility: bidders must meet the eligibility criteria.\n"
            "Minimum annual turnover shall be INR 50 lakh.",
            "The bidder must have five years of similar work experience.",
        ],
        source_document_id=source_document_id,
    )

    assert [
        (candidate.category, candidate.original_wording, candidate.source_page)
        for candidate in candidates
    ] == [
        (
            "eligibility",
            "Eligibility: bidders must meet the eligibility criteria.",
            1,
        ),
        ("financial", "Minimum annual turnover shall be INR 50 lakh.", 1),
        (
            "experience",
            "The bidder must have five years of similar work experience.",
            2,
        ),
    ]
    assert all(
        candidate.source_document_id == source_document_id
        and candidate.extraction_method == "rule_based"
        for candidate in candidates
    )
    assert all(len(candidate.content_hash) == 64 for candidate in candidates)
    assert any(finding.status == "not_found" for finding in findings)


def test_agent_reports_missing_categories_without_inventing_requirements() -> None:
    candidates, findings = TenderAnalysisAgent().analyze(
        ["This document describes the planned construction project."],
        source_document_id=uuid4(),
    )

    assert candidates == []
    assert {finding.category for finding in findings if finding.status == "not_found"} == set(
        CATEGORY_LABELS
    )
    assert all("no requirement was inferred" in finding.message for finding in findings if finding.status == "not_found")
