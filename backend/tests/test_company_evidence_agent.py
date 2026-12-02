import json
from uuid import uuid4

import pytest
from pydantic import BaseModel

from app.agents.company_evidence import (
    CompanyEvidenceAgent,
    CompanyEvidenceResponse,
)
from app.agents.tender_llm import InvalidTenderInterpretation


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


def test_company_evidence_agent_extracts_source_bound_explicit_and_uncertain_items() -> None:
    source_id = uuid4()
    turnover_quote = "Annual turnover was INR 75 lakh for FY 2024-25."
    certificate_quote = "ISO 9001 certificate valid until 31 March 2027."
    provider = MockStructuredLLMProvider(
        json.dumps(
            {
                "evidence": [
                    {
                        "category": "financial",
                        "extracted_value": "INR 75 lakh",
                        "financial_year": None,
                        "validity_period": None,
                        "source_wording": turnover_quote,
                        "source_page": 1,
                        "extraction_status": "explicit",
                    },
                    {
                        "category": "certificate",
                        "extracted_value": "ISO 9001",
                        "financial_year": None,
                        "validity_period": None,
                        "source_wording": certificate_quote,
                        "source_page": 2,
                        "extraction_status": "uncertain",
                    },
                ]
            }
        )
    )

    results = CompanyEvidenceAgent(provider).analyze(
        [turnover_quote, certificate_quote],
        source_document_id=source_id,
    )

    assert provider.response_model is CompanyEvidenceResponse
    assert "Never invent missing values" in provider.system_prompt
    assert json.loads(provider.user_prompt)["source_document_id"] == str(source_id)
    assert results[0].source_document_id == source_id
    assert results[0].category == "financial"
    assert results[0].financial_year == "FY 2024-25"
    assert results[0].source_page == 1
    assert results[0].extraction_status == "explicit"
    assert results[1].category == "certificate"
    assert results[1].validity_period == "valid until 31 March 2027"
    assert results[1].extraction_status == "uncertain"


def test_company_evidence_agent_preserves_exact_table_headers_for_each_turnover_year() -> None:
    page_text = (
        "2. Financial Information\n"
        "Financial year\n"
        "Annual turnover\n"
        "FY 2024–25\n"
        "INR 75 lakh\n"
        "FY 2023–24\n"
        "INR 68 lakh\n"
        "FY 2022–23\n"
        "INR 61 lakh"
    )
    source_wordings = [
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
    provider = MockStructuredLLMProvider(
        json.dumps(
            {
                "evidence": [
                    {
                        "category": "financial",
                        "extracted_value": value,
                        "financial_year": financial_year,
                        "validity_period": None,
                        "source_wording": source_wording,
                        "source_page": 1,
                        "extraction_status": "explicit",
                    }
                    for (value, financial_year), source_wording in zip(
                        values,
                        source_wordings,
                        strict=True,
                    )
                ]
            }
        )
    )

    results = CompanyEvidenceAgent(provider).analyze(
        [page_text],
        source_document_id=uuid4(),
    )

    assert len(results) == 3
    assert all("Annual turnover" in item.source_wording for item in results)
    assert [item.extracted_value for item in results] == [
        "INR 75 lakh",
        "INR 68 lakh",
        "INR 61 lakh",
    ]
    assert [item.financial_year for item in results] == [
        "FY 2024–25",
        "FY 2023–24",
        "FY 2022–23",
    ]
    assert all(item.source_page == 1 for item in results)
    assert "exact contiguous page excerpt" in provider.system_prompt


def test_company_evidence_agent_skips_reconstructed_noncontiguous_table_context() -> None:
    page_text = (
        "Financial year Annual turnover FY 2024–25 INR 75 lakh "
        "FY 2023–24 INR 68 lakh"
    )
    provider = MockStructuredLLMProvider(
        json.dumps(
            {
                "evidence": [
                    {
                        "category": "financial",
                        "extracted_value": "INR 68 lakh",
                        "financial_year": "FY 2023–24",
                        "validity_period": None,
                        "source_wording": "Annual turnover FY 2023–24 INR 68 lakh",
                        "source_page": 1,
                        "extraction_status": "explicit",
                    }
                ]
            }
        )
    )

    assert CompanyEvidenceAgent(provider).analyze(
        [page_text],
        source_document_id=uuid4(),
    ) == []


@pytest.mark.parametrize(
    "evidence",
    [
        {
            "category": "financial",
            "extracted_value": "INR 1 crore",
            "financial_year": None,
            "validity_period": None,
            "source_wording": "Annual turnover was INR 75 lakh.",
            "source_page": 1,
            "extraction_status": "explicit",
        },
        {
            "category": "financial",
            "extracted_value": "INR 75 lakh",
            "financial_year": "FY 2025-26",
            "validity_period": None,
            "source_wording": "Annual turnover was INR 75 lakh for FY 2024-25.",
            "source_page": 1,
            "extraction_status": "explicit",
        },
        {
            "category": "financial",
            "extracted_value": "Invented experience",
            "financial_year": None,
            "validity_period": None,
            "source_wording": "Annual turnover was INR 75 lakh.",
            "source_page": 1,
            "extraction_status": "explicit",
        },
        {
            "category": "experience",
            "extracted_value": "Five years",
            "financial_year": None,
            "validity_period": None,
            "source_wording": "Five years of relevant project experience.",
            "source_page": 2,
            "extraction_status": "explicit",
        },
    ],
)
def test_company_evidence_agent_skips_unsupported_values_or_pages(
    evidence: dict[str, object],
) -> None:
    provider = MockStructuredLLMProvider(json.dumps({"evidence": [evidence]}))

    assert CompanyEvidenceAgent(provider).analyze(
        ["Annual turnover was INR 75 lakh for FY 2024-25."],
        source_document_id=uuid4(),
    ) == []


def test_company_evidence_agent_accepts_no_supported_information() -> None:
    provider = MockStructuredLLMProvider('{"evidence":[]}')

    assert (
        CompanyEvidenceAgent(provider).analyze(
            ["A company profile without measurable claims."],
            source_document_id=uuid4(),
        )
        == []
    )


def test_company_evidence_agent_corrects_page_from_unique_exact_source_quote() -> None:
    quote = "Annual turnover was INR 75 lakh for FY 2024-25."
    provider = MockStructuredLLMProvider(
        json.dumps(
            {
                "evidence": [
                    {
                        "category": "financial",
                        "extracted_value": "INR 75 lakh",
                        "financial_year": None,
                        "validity_period": None,
                        "source_wording": quote,
                        "source_page": 2,
                        "extraction_status": "explicit",
                    }
                ]
            }
        )
    )

    result = CompanyEvidenceAgent(provider).analyze(
        [quote],
        source_document_id=uuid4(),
    )

    assert result[0].source_page == 1


def test_company_evidence_agent_skips_ambiguous_misreported_source_page() -> None:
    quote = "Annual turnover was INR 75 lakh."
    provider = MockStructuredLLMProvider(
        json.dumps(
            {
                "evidence": [
                    {
                        "category": "financial",
                        "extracted_value": "INR 75 lakh",
                        "financial_year": None,
                        "validity_period": None,
                        "source_wording": quote,
                        "source_page": 3,
                        "extraction_status": "explicit",
                    }
                ]
            }
        )
    )

    assert CompanyEvidenceAgent(provider).analyze(
        [quote, quote],
        source_document_id=uuid4(),
    ) == []


def test_company_evidence_agent_keeps_valid_items_when_an_item_is_invalid() -> None:
    valid_quote = "Annual turnover was INR 75 lakh for FY 2024-25."
    provider = MockStructuredLLMProvider(
        json.dumps(
            {
                "evidence": [
                    {
                        "category": "financial",
                        "extracted_value": "INR 75 lakh",
                        "financial_year": None,
                        "validity_period": None,
                        "source_wording": valid_quote,
                        "source_page": 1,
                        "extraction_status": "explicit",
                    },
                    {
                        "category": "experience",
                        "extracted_value": "Ten years",
                        "financial_year": None,
                        "validity_period": None,
                        "source_wording": "Ten years of experience.",
                        "source_page": 1,
                        "extraction_status": "explicit",
                    },
                ]
            }
        )
    )

    results = CompanyEvidenceAgent(provider).analyze(
        [valid_quote],
        source_document_id=uuid4(),
    )

    assert len(results) == 1
    assert results[0].source_wording == valid_quote


def test_company_evidence_agent_corrects_page_with_repeated_text_outside_batch() -> None:
    quote = "Annual turnover was INR 75 lakh for FY 2024-25."
    provider = MockStructuredLLMProvider(
        json.dumps(
            {
                "evidence": [
                    {
                        "category": "financial",
                        "extracted_value": "INR 75 lakh",
                        "financial_year": None,
                        "validity_period": None,
                        "source_wording": quote,
                        "source_page": 30,
                        "extraction_status": "explicit",
                    }
                ]
            }
        )
    )
    page_texts = [quote] + [f"Unrelated page {number}." for number in range(2, 30)]
    page_texts += [quote] + [f"Unrelated page {number}." for number in range(31, 45)]

    results = CompanyEvidenceAgent(provider).analyze(
        page_texts,
        source_document_id=uuid4(),
    )

    assert results[0].source_page == 1


def test_company_evidence_agent_rejects_malformed_output() -> None:
    provider = MockStructuredLLMProvider('{"evidence":[{"category":"unknown"}]}')

    with pytest.raises(InvalidTenderInterpretation):
        CompanyEvidenceAgent(provider).analyze(
            ["A business document."],
            source_document_id=uuid4(),
        )
