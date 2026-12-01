from hashlib import sha256
from uuid import UUID

import fitz
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.agents.company_evidence import CompanyEvidenceCandidate
from app.agents.tender_llm import InvalidTenderInterpretation
from app.core.config import settings
from app.models.company_evidence import CompanyDocument, CompanyEvidence


def create_company(client: TestClient, name: str = "Evidence Company") -> str:
    response = client.post("/api/v1/companies", json={"name": name})
    assert response.status_code == 201
    return response.json()["id"]


def make_pdf(text: str = "Annual turnover was INR 75 lakh for FY 2024-25.") -> bytes:
    document = fitz.open()
    page = document.new_page()
    page.insert_textbox(fitz.Rect(50, 50, 550, 780), text, fontsize=11)
    content = document.tobytes()
    document.close()
    return content


def upload_company_pdf(
    client: TestClient,
    company_id: str,
    content: bytes,
    filename: str = "company-record.pdf",
):
    return client.post(
        f"/api/v1/companies/{company_id}/documents",
        files={"file": (filename, content, "application/pdf")},
    )


class MockCompanyEvidenceAgent:
    def __init__(self) -> None:
        self.fail = False

    def analyze(self, page_texts: list[str], *, source_document_id):
        if self.fail:
            raise InvalidTenderInterpretation("Mock invalid model output.")
        values = [
            (
                "financial",
                "INR 75 lakh",
                "FY 2024-25",
                None,
                "Annual turnover was INR 75 lakh for FY 2024-25.",
                "explicit",
            ),
            (
                "certificate",
                "ISO 9001",
                None,
                "valid until 31 March 2027",
                "ISO 9001 certificate valid until 31 March 2027.",
                "uncertain",
            ),
        ]
        return [
            CompanyEvidenceCandidate(
                source_document_id=source_document_id,
                category=category,
                extracted_value=value,
                financial_year=financial_year,
                validity_period=validity_period,
                source_wording=wording,
                source_page=1,
                extraction_status=extraction_status,
                content_hash=sha256(
                    f"{category}|{value}|{wording}".encode("utf-8")
                ).hexdigest(),
            )
            for (
                category,
                value,
                financial_year,
                validity_period,
                wording,
                extraction_status,
            ) in values
        ]


def test_company_pdf_processing_human_review_and_verified_filter(
    client,
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    storage_root = tmp_path / "private-company-documents"
    monkeypatch.setattr(settings, "company_document_storage_dir", storage_root)
    agent = MockCompanyEvidenceAgent()
    client.app.state.company_evidence_agent = agent
    company_id = create_company(client)

    uploaded = upload_company_pdf(
        client,
        company_id,
        make_pdf(
            "Annual turnover was INR 75 lakh for FY 2024-25.\n"
            "ISO 9001 certificate valid until 31 March 2027."
        ),
        "../company-record.pdf",
    )
    assert uploaded.status_code == 202
    assert uploaded.json()["original_filename"] == "company-record.pdf"
    document_id = uploaded.json()["id"]

    documents = client.get(f"/api/v1/companies/{company_id}/documents").json()
    assert len(documents) == 1
    document = documents[0]
    assert document["id"] == document_id
    assert document["extraction_status"] == "completed"
    assert document["job_status"] == "completed"
    assert document["latest_run"]["evidence_count"] == 2
    stored_path = storage_root / company_id / f"{document_id}.pdf"
    assert stored_path.is_file()
    assert "tender_documents" not in stored_path.as_posix()

    source_pdf = client.get(
        f"/api/v1/companies/{company_id}/documents/{document_id}/file"
    )
    assert source_pdf.status_code == 200
    assert source_pdf.headers["content-type"] == "application/pdf"
    assert source_pdf.headers["content-disposition"] == "inline"

    evidence_response = client.get(f"/api/v1/companies/{company_id}/evidence")
    assert evidence_response.status_code == 200
    evidence = evidence_response.json()
    assert len(evidence) == 2
    financial = next(item for item in evidence if item["category"] == "financial")
    assert financial["extracted_value"] == "INR 75 lakh"
    assert financial["financial_year"] == "FY 2024-25"
    assert financial["source_document"] == "company-record.pdf"
    assert financial["source_page"] == 1
    assert financial["review_status"] == "pending"
    assert financial["extraction_status"] == "explicit"
    assert financial["effective_value"] is None
    assert client.get(f"/api/v1/companies/{company_id}/verified-evidence").json() == []

    edited = client.patch(
        f"/api/v1/companies/{company_id}/evidence/{financial['id']}",
        json={"reviewed_value": "Audited turnover: INR 75 lakh"},
    )
    assert edited.status_code == 200
    assert edited.json()["source_wording"] == financial["source_wording"]
    assert edited.json()["source_page"] == financial["source_page"]

    unsupported_approval = client.post(
        f"/api/v1/companies/{company_id}/evidence/{financial['id']}/review",
        json={"decision": "approved"},
    )
    assert unsupported_approval.status_code == 422
    assert unsupported_approval.json()["code"] == "evidence_value_source_unsupported"
    assert client.get(
        f"/api/v1/companies/{company_id}/evidence"
    ).json()[0]["review_status"] == "pending"

    edited = client.patch(
        f"/api/v1/companies/{company_id}/evidence/{financial['id']}",
        json={"reviewed_value": "INR 75 lakh"},
    )
    assert edited.status_code == 200
    approved = client.post(
        f"/api/v1/companies/{company_id}/evidence/{financial['id']}/review",
        json={"decision": "approved"},
    )
    assert approved.status_code == 200
    assert approved.json()["review_status"] == "approved"
    assert approved.json()["reviewed_at"] is not None
    assert approved.json()["effective_value"] == "INR 75 lakh"

    rejected = next(item for item in evidence if item["category"] == "certificate")
    reject_response = client.post(
        f"/api/v1/companies/{company_id}/evidence/{rejected['id']}/review",
        json={"decision": "rejected"},
    )
    assert reject_response.status_code == 200
    assert reject_response.json()["review_status"] == "rejected"

    verified = client.get(f"/api/v1/companies/{company_id}/verified-evidence")
    assert verified.status_code == 200
    assert [item["id"] for item in verified.json()] == [financial["id"]]
    assert verified.json()[0]["effective_value"] == "INR 75 lakh"
    persisted = client.get(f"/api/v1/companies/{company_id}/evidence").json()
    assert {item["review_status"] for item in persisted} == {"approved", "rejected"}
    with session_factory() as session:
        assert session.get(CompanyDocument, UUID(document_id)) is not None
        assert len(
            list(
                session.scalars(
                    select(CompanyEvidence).where(
                        CompanyEvidence.company_id == UUID(company_id)
                    )
                )
            )
        ) == 2


def test_company_documents_and_evidence_are_scoped_to_company(
    client,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "company_document_storage_dir", tmp_path / "private-docs")
    client.app.state.company_evidence_agent = MockCompanyEvidenceAgent()
    company_id = create_company(client, "Owner Company")
    other_company_id = create_company(client, "Other Company")
    uploaded = upload_company_pdf(client, company_id, make_pdf())
    document_id = uploaded.json()["id"]
    evidence_id = client.get(f"/api/v1/companies/{company_id}/evidence").json()[0]["id"]

    assert client.get(f"/api/v1/companies/{other_company_id}/documents").json() == []
    assert client.get(f"/api/v1/companies/{other_company_id}/evidence").json() == []
    assert (
        client.get(
            f"/api/v1/companies/{other_company_id}/documents/{document_id}/file"
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/companies/{other_company_id}/evidence/{evidence_id}/review",
            json={"decision": "approved"},
        ).status_code == 404
    )


def test_company_upload_rejects_non_pdf_bad_signature_and_oversized_file(
    client,
    monkeypatch,
) -> None:
    company_id = create_company(client)
    non_pdf = client.post(
        f"/api/v1/companies/{company_id}/documents",
        files={"file": ("profile.txt", b"not a pdf", "text/plain")},
    )
    assert non_pdf.status_code == 415

    bad_signature = upload_company_pdf(client, company_id, b"not a PDF")
    assert bad_signature.status_code == 415

    monkeypatch.setattr(settings, "tender_upload_max_bytes", 16)
    oversized = upload_company_pdf(client, company_id, b"x" * 17)
    assert oversized.status_code == 413
    assert client.get(f"/api/v1/companies/{company_id}/documents").json() == []


def test_company_evidence_job_fails_without_ollama_and_can_be_retried(
    client,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "company_document_storage_dir", tmp_path / "private-docs")
    company_id = create_company(client)
    client.app.state.company_evidence_agent = None
    uploaded = upload_company_pdf(client, company_id, make_pdf())
    document_id = uploaded.json()["id"]
    failed_document = client.get(
        f"/api/v1/companies/{company_id}/documents/{document_id}"
    ).json()
    assert failed_document["extraction_status"] == "failed"
    assert "No rule-based fallback" in failed_document["extraction_error"]
    assert client.get(f"/api/v1/companies/{company_id}/evidence").json() == []

    agent = MockCompanyEvidenceAgent()
    client.app.state.company_evidence_agent = agent
    retried = client.post(
        f"/api/v1/companies/{company_id}/documents/{document_id}/retry"
    )
    assert retried.status_code == 202
    completed = client.get(
        f"/api/v1/companies/{company_id}/documents/{document_id}"
    ).json()
    assert completed["extraction_status"] == "completed"
    assert completed["latest_run"]["status"] == "completed"
    assert len(client.get(f"/api/v1/companies/{company_id}/evidence").json()) == 2
