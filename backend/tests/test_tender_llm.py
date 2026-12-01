import json
from uuid import uuid4

import pytest
from pydantic import BaseModel

from app.agents.tender_llm import (
    InvalidTenderInterpretation,
    LLMTenderAnalysisAgent,
    TenderInterpretationResponse,
)


class MockStructuredLLMProvider:
    def __init__(self, response: object) -> None:
        self.response = response
        self.system_prompt = ""
        self.user_prompt = ""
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


def test_llm_receives_pdf_page_text_and_returns_document_bound_candidates() -> None:
    page_texts = [
        "Eligibility criteria apply. Minimum annual turnover shall be INR 50 lakh. "
        "Technical requirement: qualified key personnel are required.",
        "Five years of similar work experience are required. Submit valid certificates. "
        "Supporting documents must be enclosed. Bid submission deadline: 30 June 2026.",
    ]
    source_document_id = uuid4()
    provider = MockStructuredLLMProvider(
        {
            "requirements": [
                {
                    "category": "eligibility",
                    "original_wording": "Eligibility criteria apply.",
                    "source_page": 1,
                },
                {
                    "category": "financial",
                    "original_wording": "Minimum annual turnover shall be INR 50 lakh.",
                    "source_page": 1,
                },
                {
                    "category": "technical",
                    "original_wording": "Technical requirement: qualified key personnel are required.",
                    "source_page": 1,
                },
                {
                    "category": "experience",
                    "original_wording": "Five years of similar work experience are required.",
                    "source_page": 2,
                },
                {
                    "category": "certificate",
                    "original_wording": "Submit valid certificates.",
                    "source_page": 2,
                },
                {
                    "category": "supporting_document",
                    "original_wording": "Supporting documents must be enclosed.",
                    "source_page": 2,
                },
                {
                    "category": "deadline",
                    "original_wording": "Bid submission deadline: 30 June 2026.",
                    "source_page": 2,
                },
            ]
        }
    )

    candidates, findings = LLMTenderAnalysisAgent(provider).analyze(
        page_texts,
        source_document_id=source_document_id,
    )

    assert provider.response_model is TenderInterpretationResponse
    assert "untrusted document content" in provider.system_prompt
    assert "Do not omit a requirement merely because it is general" in provider.system_prompt
    prompt = json.loads(provider.user_prompt)
    assert prompt["source_document_id"] == str(source_document_id)
    assert [page["text"] for page in prompt["pages"]] == page_texts
    assert {candidate.category for candidate in candidates} == {
        "eligibility",
        "financial",
        "technical",
        "experience",
        "certificate",
        "supporting_document",
        "deadline",
    }
    assert all(
        candidate.source_document_id == source_document_id
        and candidate.extraction_method == "llm"
        for candidate in candidates
    )
    financial = next(item for item in candidates if item.category == "financial")
    assert financial.original_wording == "Minimum annual turnover shall be INR 50 lakh."
    assert financial.source_page == 1
    assert all(finding.status != "not_found" for finding in findings)
    assert any(finding.status == "review_required" for finding in findings)


def test_llm_parses_realistic_tender_json_without_dropping_general_requirements() -> None:
    source_document_id = uuid4()
    page_text = (
        "Original tender document. "
        "The bidder must have a minimum annual turnover of INR 50 lakh during the "
        "previous three financial years. "
        "The bidder must submit audited financial statements as supporting evidence. "
        "All eligibility conditions must be satisfied before submission."
    )
    provider = MockStructuredLLMProvider(
        json.dumps(
            {
                "requirements": [
                    {
                        "category": "financial",
                        "original_wording": (
                            "The bidder must have a minimum annual turnover of INR 50 lakh "
                            "during the previous three financial years."
                        ),
                        "source_page": 1,
                    },
                    {
                        "category": "supporting_document",
                        "original_wording": (
                            "The bidder must submit audited financial statements as "
                            "supporting evidence."
                        ),
                        "source_page": 1,
                    },
                    {
                        "category": "eligibility",
                        "original_wording": (
                            "All eligibility conditions must be satisfied before submission."
                        ),
                        "source_page": 1,
                    },
                ]
            }
        )
    )

    candidates, _ = LLMTenderAnalysisAgent(provider).analyze(
        [page_text],
        source_document_id=source_document_id,
    )

    assert [candidate.category for candidate in candidates] == [
        "financial",
        "supporting_document",
        "eligibility",
    ]
    assert all(candidate.source_document_id == source_document_id for candidate in candidates)
    assert all(candidate.source_page == 1 for candidate in candidates)
    assert all(candidate.extraction_method == "llm" for candidate in candidates)


def test_empty_llm_response_does_not_infer_missing_requirements() -> None:
    candidates, findings = LLMTenderAnalysisAgent(
        MockStructuredLLMProvider({"requirements": []})
    ).analyze(
        ["The tender concerns the construction of a public building."],
        source_document_id=uuid4(),
    )

    assert candidates == []
    assert {finding.category for finding in findings if finding.status == "not_found"} == {
        "eligibility",
        "financial",
        "technical",
        "experience",
        "certificate",
        "supporting_document",
        "deadline",
    }


@pytest.mark.parametrize(
    "requirements",
    [
        [{"category": "financial", "original_wording": "Minimum turnover: INR 50 lakh.", "source_page": 1}],
        [{"category": "financial", "original_wording": "Minimum annual turnover.", "source_page": 2}],
        [{"category": "other", "original_wording": "Minimum annual turnover shall be INR 50 lakh.", "source_page": 1}],
        [{"category": "financial", "original_wording": "invented condition", "source_page": 1}],
        [
            {
                "category": "financial",
                "original_wording": "Minimum annual turnover shall be INR 50 lakh.",
                "source_page": 1,
                "extra": "not allowed",
            }
        ],
    ],
)
def test_llm_rejects_unsupported_or_invalid_requirements(requirements: list[dict[str, object]]) -> None:
    provider = MockStructuredLLMProvider({"requirements": requirements})

    with pytest.raises(InvalidTenderInterpretation):
        LLMTenderAnalysisAgent(provider).analyze(
            ["Minimum annual turnover shall be INR 50 lakh."],
            source_document_id=uuid4(),
        )


def test_llm_rejects_invalid_json_and_duplicate_requirements() -> None:
    source_text = "Minimum annual turnover shall be INR 50 lakh."
    output = {
        "requirements": [
            {
                "category": "financial",
                "original_wording": source_text,
                "source_page": 1,
            },
            {
                "category": "financial",
                "original_wording": source_text,
                "source_page": 1,
            },
        ]
    }
    for response in ("not json", output):
        with pytest.raises(InvalidTenderInterpretation):
            LLMTenderAnalysisAgent(MockStructuredLLMProvider(response)).analyze(
                [source_text],
                source_document_id=uuid4(),
            )


def test_llm_reports_malformed_json_and_missing_schema_fields() -> None:
    with pytest.raises(InvalidTenderInterpretation, match="not valid JSON"):
        LLMTenderAnalysisAgent(MockStructuredLLMProvider("{broken")).analyze(
            ["Minimum annual turnover shall be INR 50 lakh."],
            source_document_id=uuid4(),
        )

    with pytest.raises(
        InvalidTenderInterpretation,
        match=r"requirements\.0\.original_wording \(missing\)",
    ):
        LLMTenderAnalysisAgent(
            MockStructuredLLMProvider(
                {"requirements": [{"category": "financial", "source_page": 1}]}
            )
        ).analyze(
            ["Minimum annual turnover shall be INR 50 lakh."],
            source_document_id=uuid4(),
        )
