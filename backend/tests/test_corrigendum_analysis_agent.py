import json
from uuid import uuid4

import pytest
from pydantic import BaseModel

from app.agents.corrigendum_analysis import (
    ApprovedRequirement,
    CorrigendumAnalysisAgent,
    CorrigendumInterpretationResponse,
)
from app.agents.tender_llm import InvalidTenderInterpretation


class MockStructuredLLMProvider:
    def __init__(self, response: object) -> None:
        self.response = response
        self.user_prompt = ""
        self.system_prompt = ""
        self.response_model: type[BaseModel] | None = None

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type[BaseModel],
    ) -> object:
        self.system_prompt = system_prompt
        self.user_prompt = user_prompt
        self.response_model = response_model
        return self.response


class SequenceStructuredLLMProvider:
    def __init__(self, responses: list[object]) -> None:
        self.responses = list(responses)
        self.user_prompts: list[str] = []
        self.system_prompts: list[str] = []

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type[BaseModel],
    ) -> object:
        self.system_prompts.append(system_prompt)
        self.user_prompts.append(user_prompt)
        return self.responses.pop(0)


def baseline_requirements() -> list[ApprovedRequirement]:
    return [
        ApprovedRequirement(
            version_id=uuid4(),
            version_kind="requirement",
            lineage_id=uuid4(),
            category="financial",
            wording="Minimum annual turnover shall be INR 50 lakh.",
            source_document_id=uuid4(),
            source_page=1,
        ),
        ApprovedRequirement(
            version_id=uuid4(),
            version_kind="requirement",
            lineage_id=uuid4(),
            category="deadline",
            wording="Bid submission deadline: 30 June 2026.",
            source_document_id=uuid4(),
            source_page=2,
        ),
    ]


def modified_change_response(baseline_version_id: str) -> str:
    wording = "Minimum annual turnover shall be INR 75 lakh."
    return json.dumps(
        {
            "changes": [
                {
                    "category": "financial",
                    "change_type": "modified",
                    "baseline_version_id": baseline_version_id,
                    "source_wording": wording,
                    "amended_wording": wording,
                    "source_page": 1,
                }
            ]
        }
    )


def test_corrigendum_agent_corrects_a_valid_uuid_outside_the_approved_baseline() -> None:
    baseline = baseline_requirements()
    baseline_ids = {item.version_id for item in baseline}
    invalid_version_id = uuid4()
    while invalid_version_id in baseline_ids:
        invalid_version_id = uuid4()
    provider = SequenceStructuredLLMProvider(
        [
            modified_change_response(str(invalid_version_id)),
            modified_change_response(str(baseline[0].version_id)),
        ]
    )

    candidates = CorrigendumAnalysisAgent(provider).analyze(
        ["Minimum annual turnover shall be INR 75 lakh."],
        source_document_id=uuid4(),
        baseline_requirements=baseline,
    )

    assert len(provider.user_prompts) == 2
    initial_prompt = json.loads(provider.user_prompts[0])
    assert initial_prompt["valid_baseline_version_ids"] == [
        str(item.version_id) for item in baseline
    ]
    correction_prompt = json.loads(provider.user_prompts[1])
    assert correction_prompt["valid_baseline_version_ids"] == [
        str(item.version_id) for item in baseline
    ]
    assert "must exactly match" in correction_prompt["baseline_id_validation_error"]
    assert candidates[0].baseline_requirement_id == baseline[0].version_id


def test_corrigendum_agent_fails_if_corrected_baseline_uuid_is_still_unknown() -> None:
    baseline = baseline_requirements()
    baseline_ids = {item.version_id for item in baseline}
    invalid_version_id = uuid4()
    while invalid_version_id in baseline_ids:
        invalid_version_id = uuid4()
    provider = SequenceStructuredLLMProvider(
        [
            modified_change_response(str(invalid_version_id)),
            modified_change_response(str(invalid_version_id)),
        ]
    )

    with pytest.raises(
        InvalidTenderInterpretation,
        match="must exactly match one of the current approved requirement IDs",
    ):
        CorrigendumAnalysisAgent(provider).analyze(
            ["Minimum annual turnover shall be INR 75 lakh."],
            source_document_id=uuid4(),
            baseline_requirements=baseline,
        )

    assert len(provider.user_prompts) == 2


def test_corrigendum_agent_extracts_added_modified_and_removed_changes() -> None:
    baseline = baseline_requirements()
    modified_text = "Minimum annual turnover shall be INR 75 lakh."
    added_text = "Submit a valid GST certificate."
    removed_evidence = "The bid submission deadline is deleted."
    provider = MockStructuredLLMProvider(
        json.dumps(
            {
            "changes": [
                {
                    "category": "financial",
                    "change_type": "modified",
                    "baseline_version_id": str(baseline[0].version_id),
                    "source_wording": modified_text,
                    "amended_wording": modified_text,
                    "source_page": 1,
                },
                {
                    "category": "certificate",
                    "change_type": "added",
                    "baseline_version_id": None,
                    "source_wording": added_text,
                    "amended_wording": added_text,
                    "source_page": 1,
                },
                {
                    "category": "deadline",
                    "change_type": "removed",
                    "baseline_version_id": str(baseline[1].version_id),
                    "source_wording": removed_evidence,
                    "amended_wording": None,
                    "source_page": 2,
                },
            ]
            }
        )
    )
    document_id = uuid4()

    candidates = CorrigendumAnalysisAgent(provider).analyze(
        [f"{modified_text} {added_text}", removed_evidence],
        source_document_id=document_id,
        baseline_requirements=baseline,
    )

    assert provider.response_model is CorrigendumInterpretationResponse
    assert "explicit added, modified, or removed" in provider.system_prompt
    prompt = json.loads(provider.user_prompt)
    assert prompt["source_document_id"] == str(document_id)
    assert len(prompt["current_approved_requirements"]) == 2
    assert [item.change_type for item in candidates] == ["modified", "added", "removed"]
    assert candidates[0].original_wording == baseline[0].wording
    assert candidates[0].original_source_document_id == baseline[0].source_document_id
    assert candidates[0].original_source_page == baseline[0].source_page
    assert candidates[0].baseline_requirement_id == baseline[0].version_id
    assert candidates[1].baseline_requirement_id is None
    assert candidates[1].lineage_id
    assert candidates[2].amended_wording is None
    assert candidates[2].baseline_requirement_id == baseline[1].version_id


def test_corrigendum_agent_uses_exact_amended_clause_when_model_quotes_old_baseline() -> None:
    baseline = baseline_requirements()
    amended_text = "Minimum annual turnover shall be INR 1 crore."
    provider = MockStructuredLLMProvider(
        json.dumps(
            {
                "changes": [
                    {
                        "category": "financial",
                        "change_type": "modified",
                        "baseline_version_id": str(baseline[0].version_id),
                        "source_wording": baseline[0].wording,
                        "amended_wording": amended_text,
                        "source_page": 1,
                    }
                ]
            }
        )
    )

    candidates = CorrigendumAnalysisAgent(provider).analyze(
        [f"Amended tender document. {amended_text}"],
        source_document_id=uuid4(),
        baseline_requirements=baseline,
    )

    assert candidates[0].source_wording == amended_text
    assert candidates[0].amended_wording == amended_text


def test_corrigendum_agent_rejects_unsupported_text_bundled_into_amendment() -> None:
    baseline = baseline_requirements()
    turnover_clause = (
        "The bidder must have a minimum annual turnover of INR 1 crore during the "
        "previous three financial years."
    )
    financial_documents_clause = (
        "The bidder must submit audited financial statements as supporting evidence."
    )
    eligibility_clause = "All eligibility conditions must be satisfied before submission."
    bundled_amendment = (
        f"{turnover_clause} {financial_documents_clause} {eligibility_clause}"
    )
    provider = MockStructuredLLMProvider(
        json.dumps(
            {
                "changes": [
                    {
                        "category": "financial",
                        "change_type": "modified",
                        "baseline_version_id": str(baseline[0].version_id),
                        "source_wording": turnover_clause,
                        "amended_wording": bundled_amendment,
                        "source_page": 1,
                    }
                ]
            }
        )
    )

    with pytest.raises(InvalidTenderInterpretation, match="not supported"):
        CorrigendumAnalysisAgent(provider).analyze(
            [bundled_amendment],
            source_document_id=uuid4(),
            baseline_requirements=baseline,
        )


def test_corrigendum_agent_keeps_independent_clauses_separately_source_cited() -> None:
    baseline = baseline_requirements()
    clauses = [
        (
            "financial",
            "modified",
            baseline[0].version_id,
            "The bidder must have a minimum annual turnover of INR 1 crore during the "
            "previous three financial years.",
        ),
        (
            "supporting_document",
            "added",
            None,
            "The bidder must submit audited financial statements as supporting evidence.",
        ),
        (
            "eligibility",
            "added",
            None,
            "All eligibility conditions must be satisfied before submission.",
        ),
    ]
    provider = MockStructuredLLMProvider(
        json.dumps(
            {
                "changes": [
                    {
                        "category": category,
                        "change_type": change_type,
                        "baseline_version_id": (
                            str(baseline_id) if baseline_id is not None else None
                        ),
                        "source_wording": wording,
                        "amended_wording": wording,
                        "source_page": 1,
                    }
                    for category, change_type, baseline_id, wording in clauses
                ]
            }
        )
    )
    page_text = " ".join(clause[3] for clause in clauses)

    candidates = CorrigendumAnalysisAgent(provider).analyze(
        [page_text],
        source_document_id=uuid4(),
        baseline_requirements=baseline,
    )

    assert len(candidates) == 3
    assert [candidate.category for candidate in candidates] == [
        "financial",
        "supporting_document",
        "eligibility",
    ]
    assert [candidate.source_wording for candidate in candidates] == [
        clause[3] for clause in clauses
    ]
    assert [candidate.source_page for candidate in candidates] == [1, 1, 1]


def test_corrigendum_agent_rejects_bundled_statements_even_when_all_are_cited() -> None:
    baseline = baseline_requirements()
    clauses = [
        "The bidder must have a minimum annual turnover of INR 1 crore during the "
        "previous three financial years.",
        "The bidder must submit audited financial statements as supporting evidence.",
        "All eligibility conditions must be satisfied before submission.",
    ]
    bundled_text = " ".join(clauses)
    provider = MockStructuredLLMProvider(
        json.dumps(
            {
                "changes": [
                    {
                        "category": "financial",
                        "change_type": "modified",
                        "baseline_version_id": str(baseline[0].version_id),
                        "source_wording": bundled_text,
                        "amended_wording": bundled_text,
                        "source_page": 1,
                    }
                ]
            }
        )
    )

    with pytest.raises(InvalidTenderInterpretation, match="independently assessable"):
        CorrigendumAnalysisAgent(provider).analyze(
            [bundled_text],
            source_document_id=uuid4(),
            baseline_requirements=baseline,
        )


@pytest.mark.parametrize(
    "change",
    [
        {
            "category": "financial",
            "change_type": "modified",
            "baseline_version_id": None,
            "source_wording": "Minimum annual turnover shall be INR 75 lakh.",
            "amended_wording": "Minimum annual turnover shall be INR 75 lakh.",
            "source_page": 1,
        },
        {
            "category": "financial",
            "change_type": "modified",
            "baseline_version_id": "unknown",
            "source_wording": "Invented amendment",
            "amended_wording": "Invented amendment",
            "source_page": 1,
        },
        {
            "category": "financial",
            "change_type": "added",
            "baseline_version_id": "unknown",
            "source_wording": "Minimum annual turnover shall be INR 75 lakh.",
            "amended_wording": "Minimum annual turnover shall be INR 75 lakh.",
            "source_page": 1,
        },
        {
            "category": "financial",
            "change_type": "removed",
            "baseline_version_id": "financial",
            "source_wording": "The requirement is deleted.",
            "amended_wording": "Replacement requirement",
            "source_page": 1,
        },
        {
            "category": "financial",
            "change_type": "modified",
            "baseline_version_id": "financial",
            "source_wording": "Minimum annual turnover shall be INR 75 lakh.",
            "amended_wording": "A made-up replacement.",
            "source_page": 1,
        },
    ],
)
def test_corrigendum_agent_rejects_unsupported_or_invalid_changes(
    change: dict[str, object],
) -> None:
    baseline = baseline_requirements()
    if change["baseline_version_id"] == "financial":
        change["baseline_version_id"] = str(baseline[0].version_id)
    elif change["baseline_version_id"] == "unknown":
        change["baseline_version_id"] = str(uuid4())
    response = MockStructuredLLMProvider(json.dumps({"changes": [change]}))

    with pytest.raises(InvalidTenderInterpretation):
        CorrigendumAnalysisAgent(response).analyze(
            ["Minimum annual turnover shall be INR 75 lakh."],
            source_document_id=uuid4(),
            baseline_requirements=baseline,
        )


def test_corrigendum_agent_rejects_invalid_json_and_out_of_range_page() -> None:
    baseline = baseline_requirements()
    for response in (
        "not json",
        json.dumps({
            "changes": [
                {
                    "category": "financial",
                    "change_type": "modified",
                    "baseline_version_id": str(baseline[0].version_id),
                    "source_wording": "Minimum annual turnover shall be INR 75 lakh.",
                    "amended_wording": "Minimum annual turnover shall be INR 75 lakh.",
                    "source_page": 2,
                }
            ]
        }),
    ):
        with pytest.raises(InvalidTenderInterpretation):
            CorrigendumAnalysisAgent(MockStructuredLLMProvider(response)).analyze(
                ["Minimum annual turnover shall be INR 75 lakh."],
                source_document_id=uuid4(),
                baseline_requirements=baseline,
            )
