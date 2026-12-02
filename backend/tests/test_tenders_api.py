import json
from pathlib import Path
from uuid import UUID

import fitz
from fastapi.testclient import TestClient
from tests.conftest import authenticate_test_client
from pydantic import BaseModel
from sqlalchemy import select

from app.agents.tender_llm import LLMTenderAnalysisAgent
from app.core.config import settings
from app.main import create_app
from app.models.job import Job
from app.models.tender import TenderAnalysisRun, TenderDocument, TenderRequirement


def create_company_and_tender(client, *, company_name: str = "Tender Company") -> tuple[str, str]:
    company_response = client.post("/api/v1/companies", json={"name": company_name})
    assert company_response.status_code == 201
    company_id = company_response.json()["id"]
    tender_response = client.post(
        f"/api/v1/companies/{company_id}/tenders",
        json={
            "title": "Road construction tender",
            "tender_number": "PWD-2026-01",
            "procuring_entity": "Public Works Department",
        },
    )
    assert tender_response.status_code == 201
    return company_id, tender_response.json()["id"]


def make_pdf(*pages: str) -> bytes:
    document = fitz.open()
    for text in pages:
        page = document.new_page()
        if text:
            page.insert_textbox(
                fitz.Rect(50, 50, 550, 780),
                text,
                fontsize=11,
            )
    content = document.tobytes()
    document.close()
    return content


def upload_pdf(client, company_id: str, tender_id: str, data: bytes, filename: str = "tender.pdf"):
    return client.post(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/documents",
        files={"file": (filename, data, "application/pdf")},
    )


def test_tender_crud_is_scoped_to_company(client) -> None:
    company_id, tender_id = create_company_and_tender(client)
    other_company_id, other_tender_id = create_company_and_tender(
        client,
        company_name="Another Tender Company",
    )

    listed = client.get(f"/api/v1/companies/{company_id}/tenders")
    assert listed.status_code == 200
    assert [tender["id"] for tender in listed.json()] == [tender_id]

    retrieved = client.get(f"/api/v1/companies/{company_id}/tenders/{tender_id}")
    assert retrieved.status_code == 200
    assert retrieved.json()["company_id"] == company_id

    updated = client.patch(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}",
        json={"title": "Updated tender title"},
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Updated tender title"

    hidden = client.get(f"/api/v1/companies/{other_company_id}/tenders/{tender_id}")
    assert hidden.status_code == 404
    other_company_tenders = client.get(
        f"/api/v1/companies/{other_company_id}/tenders"
    ).json()
    assert [tender["id"] for tender in other_company_tenders] == [other_tender_id]


def test_original_pdf_is_processed_and_requirements_keep_source_pages(
    client,
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    private_storage = tmp_path / "private-tender-documents"
    monkeypatch.setattr(settings, "tender_document_storage_dir", private_storage)
    company_id, tender_id = create_company_and_tender(client)
    original_wording = "Minimum annual turnover shall be INR 50 lakh."
    pdf_content = make_pdf(
        "Eligibility criteria: bidders must meet the stated eligibility requirements.\n"
        f"{original_wording}\n"
        "Technical requirement: the bidder shall provide qualified key personnel.\n"
        "The bidder must show five years of similar work experience.\n"
        "Valid certificates must be attached with supporting documents.\n"
        "Bid submission deadline: 30 June 2026.",
        "A general project description without additional conditions.",
    )

    uploaded = upload_pdf(client, company_id, tender_id, pdf_content, "../original.pdf")
    assert uploaded.status_code == 202
    assert uploaded.json()["original_filename"] == "original.pdf"
    document_id = uploaded.json()["id"]

    document_response = client.get(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/documents/{document_id}"
    )
    assert document_response.status_code == 200
    document = document_response.json()
    assert document["extraction_status"] == "completed"
    assert document["job_status"] == "completed"
    assert document["page_count"] == 2
    assert document["latest_analysis"]["review_required"] is True
    assert document["latest_analysis"]["status"] == "completed"
    assert Path(document["original_filename"]).name == document["original_filename"]

    requirements_response = client.get(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements"
    )
    assert requirements_response.status_code == 200
    requirements = requirements_response.json()
    assert {requirement["category"] for requirement in requirements} == {
        "eligibility",
        "financial",
        "technical",
        "experience",
        "certificate",
        "supporting_document",
        "deadline",
    }
    financial = next(item for item in requirements if item["category"] == "financial")
    assert financial["original_wording"] == original_wording
    assert financial["source_page"] == 1
    assert financial["document_id"] == document_id
    assert financial["source_document"] == "original.pdf"
    assert financial["extraction_method"] == "rule_based"
    assert financial["review_status"] == "pending"
    assert financial["reviewed_wording"] is None
    assert any(
        finding["category"] == "analysis" and finding["status"] == "review_required"
        for finding in document["latest_analysis"]["findings"]
    )
    no_requirements_confirmation = client.post(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/documents/"
        f"{document_id}/confirm-no-requirements",
        json={"confirmed": True},
    )
    assert no_requirements_confirmation.status_code == 409

    stored_files = list(private_storage.rglob("*.pdf"))
    assert len(stored_files) == 1
    assert "original.pdf" not in stored_files[0].name

    with session_factory() as session:
        stored_document = session.get(TenderDocument, UUID(document_id))
        assert stored_document is not None
        job = session.get(Job, stored_document.current_job_id)
        assert job is not None and job.status == "completed"
        assert len(
            list(
                session.scalars(
                    select(TenderRequirement).where(
                        TenderRequirement.document_id == UUID(document_id)
                    )
                )
            )
        ) == 7
        assert session.scalar(
            select(TenderAnalysisRun).where(
                TenderAnalysisRun.document_id == UUID(document_id)
            )
        )

    duplicate = upload_pdf(client, company_id, tender_id, pdf_content)
    assert duplicate.status_code == 409


def test_upload_rejects_non_pdf_bad_signature_and_oversized_file(
    client,
    tmp_path,
    monkeypatch,
) -> None:
    storage = tmp_path / "private"
    monkeypatch.setattr(settings, "tender_document_storage_dir", storage)
    company_id, tender_id = create_company_and_tender(client)
    url = f"/api/v1/companies/{company_id}/tenders/{tender_id}/documents"

    wrong_extension = client.post(
        url,
        files={"file": ("tender.txt", b"%PDF-1.7", "application/pdf")},
    )
    assert wrong_extension.status_code == 415

    bad_signature = upload_pdf(client, company_id, tender_id, b"not a PDF")
    assert bad_signature.status_code == 415

    monkeypatch.setattr(settings, "tender_upload_max_bytes", 32)
    oversized = upload_pdf(client, company_id, tender_id, b"%PDF-" + b"x" * 40)
    assert oversized.status_code == 413
    assert client.get(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/documents"
    ).json() == []
    if storage.exists():
        assert not list(storage.rglob("*.pdf"))


def test_scanned_or_textless_pdf_reports_ocr_requirement(
    client,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "tender_document_storage_dir", tmp_path / "private")
    company_id, tender_id = create_company_and_tender(client)

    uploaded = upload_pdf(client, company_id, tender_id, make_pdf(""))
    assert uploaded.status_code == 202
    document_id = uploaded.json()["id"]
    document = client.get(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/documents/{document_id}"
    ).json()

    assert document["extraction_status"] == "needs_ocr"
    assert document["job_status"] == "completed"
    assert "OCR is not available" in document["extraction_error"]
    assert any(
        finding["status"] == "needs_ocr"
        for finding in document["latest_analysis"]["findings"]
    )
    assert client.get(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements"
    ).json() == []


def test_unreadable_pdf_failure_is_visible_and_retryable(
    client,
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "tender_document_storage_dir", tmp_path / "private")
    company_id, tender_id = create_company_and_tender(client)

    uploaded = upload_pdf(client, company_id, tender_id, b"%PDF-1.7\nnot a real PDF")
    assert uploaded.status_code == 202
    document_id = uploaded.json()["id"]
    path = f"/api/v1/companies/{company_id}/tenders/{tender_id}/documents/{document_id}"
    failed = client.get(path).json()
    assert failed["extraction_status"] == "failed"
    assert failed["job_status"] == "failed"
    assert failed["latest_analysis"]["error_code"] == "invalid_pdf"
    assert "valid PDF" in failed["extraction_error"]

    retried = client.post(f"{path}/retry")
    assert retried.status_code == 202
    after_retry = client.get(path).json()
    assert after_retry["extraction_status"] == "failed"
    assert after_retry["job_status"] == "failed"
    with session_factory() as session:
        jobs = list(
            session.scalars(
                select(Job).where(
                    Job.company_id == UUID(company_id),
                    Job.job_type == "tender.analyze_original",
                )
            )
        )
        assert len(jobs) == 2
        runs = list(
            session.scalars(
                select(TenderAnalysisRun).where(
                    TenderAnalysisRun.document_id == UUID(document_id)
                )
            )
        )
        assert len(runs) == 2


def test_missing_requirements_are_reported_without_inference(
    client,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "tender_document_storage_dir", tmp_path / "private")
    company_id, tender_id = create_company_and_tender(client)
    uploaded = upload_pdf(
        client,
        company_id,
        tender_id,
        make_pdf("The tender concerns the construction of a public building."),
    )
    assert uploaded.status_code == 202
    document_id = uploaded.json()["id"]
    document = client.get(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/documents/{document_id}"
    ).json()

    assert document["extraction_status"] == "completed"
    assert client.get(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements"
    ).json() == []
    missing_categories = {
        finding["category"]
        for finding in document["latest_analysis"]["findings"]
        if finding["status"] == "not_found"
    }
    assert missing_categories == {
        "eligibility",
        "financial",
        "technical",
        "experience",
        "certificate",
        "supporting_document",
        "deadline",
    }


def test_llm_analysis_binds_source_and_retry_updates_without_duplicate_requirements(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "tender_document_storage_dir", tmp_path / "private")
    wording = "Minimum annual turnover shall be INR 50 lakh."

    class FixedProvider:
        def generate_structured(
            self,
            *,
            system_prompt: str,
            user_prompt: str,
            response_model: type[BaseModel],
        ) -> object:
            assert wording in user_prompt
            assert "untrusted document content" in system_prompt
            return {
                "requirements": [
                    {
                        "category": "financial",
                        "original_wording": wording,
                        "source_page": 1,
                    }
                ]
            }

    app = create_app(
        session_factory,
        tender_analysis_agent=LLMTenderAnalysisAgent(FixedProvider()),
    )
    with TestClient(app) as llm_client:
        authenticate_test_client(llm_client)
        company_id, tender_id = create_company_and_tender(llm_client)
        uploaded = upload_pdf(
            llm_client,
            company_id,
            tender_id,
            make_pdf(wording),
        )
        assert uploaded.status_code == 202
        document_id = uploaded.json()["id"]
        document_path = (
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/documents/{document_id}"
        )
        completed = llm_client.get(document_path).json()
        assert completed["extraction_status"] == "completed"
        assert completed["latest_analysis"]["review_required"] is True
        initial_requirements = llm_client.get(
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements"
        ).json()
        assert len(initial_requirements) == 1
        requirement = initial_requirements[0]
        assert requirement["document_id"] == document_id
        assert requirement["source_page"] == 1
        assert requirement["original_wording"] == wording
        assert requirement["extraction_method"] == "llm"
        assert requirement["review_status"] == "pending"

        approved = llm_client.post(
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements/"
            f"{requirement['id']}/review",
            json={"decision": "approved"},
        )
        assert approved.status_code == 200
        assert approved.json()["review_status"] == "approved"

        with session_factory() as session:
            stored_document = session.get(TenderDocument, UUID(document_id))
            assert stored_document is not None
            previous_job = session.get(Job, stored_document.current_job_id)
            assert previous_job is not None
            stored_document.extraction_status = "failed"
            previous_job.status = "failed"
            session.commit()

        retried = llm_client.post(f"{document_path}/retry")
        assert retried.status_code == 202
        after_retry = llm_client.get(document_path).json()
        assert after_retry["extraction_status"] == "completed"
        latest_requirements = llm_client.get(
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements"
        ).json()
        assert len(latest_requirements) == 1
        assert latest_requirements[0]["id"] == requirement["id"]
        assert latest_requirements[0]["analysis_run_id"] == after_retry["latest_analysis"]["id"]
        assert latest_requirements[0]["review_status"] == "approved"

        with session_factory() as session:
            document_requirements = list(
                session.scalars(
                    select(TenderRequirement).where(
                        TenderRequirement.document_id == UUID(document_id)
                    )
                )
            )
            analysis_runs = list(
                session.scalars(
                    select(TenderAnalysisRun).where(
                        TenderAnalysisRun.document_id == UUID(document_id)
                    )
                )
            )
            assert len(document_requirements) == 1
            assert len(analysis_runs) == 2


def test_realistic_llm_requirements_persist_pending_with_exact_source_references(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "tender_document_storage_dir", tmp_path / "private")
    wording_by_category = {
        "financial": (
            "The bidder must have a minimum annual turnover of INR 50 lakh during the "
            "previous three financial years."
        ),
        "supporting_document": (
            "The bidder must submit audited financial statements as supporting evidence."
        ),
        "eligibility": "All eligibility conditions must be satisfied before submission.",
    }

    class FixedProvider:
        def generate_structured(
            self,
            *,
            system_prompt: str,
            user_prompt: str,
            response_model: type[BaseModel],
        ) -> object:
            return json.dumps(
                {
                    "requirements": [
                        {
                            "category": category,
                            "original_wording": wording,
                            "source_page": 1,
                        }
                        for category, wording in wording_by_category.items()
                    ]
                }
            )

    app = create_app(
        session_factory,
        app_settings=settings.model_copy(update={"tender_llm_provider": "rule_based"}),
        tender_analysis_agent=LLMTenderAnalysisAgent(FixedProvider()),
    )
    with TestClient(app) as llm_client:
        authenticate_test_client(llm_client)
        company_id, tender_id = create_company_and_tender(llm_client)
        page_text = "Original tender document.\n" + "\n".join(wording_by_category.values())
        uploaded = upload_pdf(
            llm_client,
            company_id,
            tender_id,
            make_pdf(page_text),
            "original-tender.pdf",
        )
        assert uploaded.status_code == 202
        document_id = uploaded.json()["id"]

        document = llm_client.get(
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/documents/{document_id}"
        ).json()
        assert document["extraction_status"] == "completed"
        assert document["latest_analysis"]["review_required"] is True

        requirements = llm_client.get(
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements"
        ).json()
        assert {item["category"]: item["original_wording"] for item in requirements} == (
            wording_by_category
        )
        assert all(
            item["document_id"] == document_id
            and item["source_page"] == 1
            and item["review_status"] == "pending"
            and item["extraction_method"] == "llm"
            for item in requirements
        )
        with session_factory() as session:
            stored = list(
                session.scalars(
                    select(TenderRequirement).where(
                        TenderRequirement.document_id == UUID(document_id)
                    )
                )
            )
            assert len(stored) == 3
            assert all(item.review_status == "pending" for item in stored)


def test_completed_original_without_candidates_can_be_reanalyzed(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "tender_document_storage_dir", tmp_path / "private")
    wording = "Minimum annual turnover shall be INR 50 lakh."

    class SequenceProvider:
        def __init__(self) -> None:
            self.responses = iter(
                [
                    {"requirements": []},
                    {
                        "requirements": [
                            {
                                "category": "financial",
                                "original_wording": wording,
                                "source_page": 1,
                            }
                        ]
                    },
                ]
            )

        def generate_structured(
            self,
            *,
            system_prompt: str,
            user_prompt: str,
            response_model: type[BaseModel],
        ) -> object:
            return next(self.responses)

    app = create_app(
        session_factory,
        app_settings=settings.model_copy(update={"tender_llm_provider": "rule_based"}),
        tender_analysis_agent=LLMTenderAnalysisAgent(SequenceProvider()),
    )
    with TestClient(app) as llm_client:
        authenticate_test_client(llm_client)
        company_id, tender_id = create_company_and_tender(llm_client)
        uploaded = upload_pdf(
            llm_client,
            company_id,
            tender_id,
            make_pdf(wording),
        )
        document_id = uploaded.json()["id"]
        document_path = (
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/documents/{document_id}"
        )

        initial = llm_client.get(document_path).json()
        assert initial["extraction_status"] == "completed"
        assert llm_client.get(
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements"
        ).json() == []

        reprocessed = llm_client.post(f"{document_path}/retry")
        assert reprocessed.status_code == 202
        candidates = llm_client.get(
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements"
        ).json()
        assert len(candidates) == 1
        assert candidates[0]["original_wording"] == wording
        assert candidates[0]["review_status"] == "pending"

        approved = llm_client.post(
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements/"
            f"{candidates[0]['id']}/review",
            json={"decision": "approved"},
        )
        assert approved.status_code == 200
        assert approved.json()["review_status"] == "approved"

        duplicate_reprocess = llm_client.post(f"{document_path}/retry")
        assert duplicate_reprocess.status_code == 409


def test_empty_llm_output_with_possible_requirement_is_only_a_warning(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "tender_document_storage_dir", tmp_path / "private")

    class EmptyProvider:
        def generate_structured(
            self,
            *,
            system_prompt: str,
            user_prompt: str,
            response_model: type[BaseModel],
        ) -> object:
            return {"requirements": []}

    app = create_app(
        session_factory,
        app_settings=settings.model_copy(update={"tender_llm_provider": "rule_based"}),
        tender_analysis_agent=LLMTenderAnalysisAgent(EmptyProvider()),
    )
    with TestClient(app) as client:
        authenticate_test_client(client)
        company_id, tender_id = create_company_and_tender(client)
        uploaded = upload_pdf(
            client,
            company_id,
            tender_id,
            make_pdf("Minimum annual turnover shall be INR 50 lakh."),
        )
        document_id = uploaded.json()["id"]
        base_url = (
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/documents/{document_id}"
        )
        document = client.get(base_url).json()

        assert document["extraction_status"] == "completed"
        assert document["latest_analysis"]["review_required"] is True
        assert document["latest_analysis"]["no_requirements_reviewed_at"] is None
        finding = next(
            item
            for item in document["latest_analysis"]["findings"]
            if item["category"] == "empty_result"
        )
        assert finding["status"] == "review_required"
        assert "financial" in finding["message"]
        assert "page(s) 1" in finding["message"]
        assert "no rule-based passages were stored as requirements" in finding["message"]
        assert client.get(
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements"
        ).json() == []

        with session_factory() as session:
            assert list(
                session.scalars(
                    select(TenderRequirement).where(
                        TenderRequirement.document_id == UUID(document_id)
                    )
                )
            ) == []


def test_empty_result_requires_explicit_human_confirmation(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "tender_document_storage_dir", tmp_path / "private")

    class EmptyProvider:
        def generate_structured(
            self,
            *,
            system_prompt: str,
            user_prompt: str,
            response_model: type[BaseModel],
        ) -> object:
            return {"requirements": []}

    app = create_app(
        session_factory,
        app_settings=settings.model_copy(update={"tender_llm_provider": "rule_based"}),
        tender_analysis_agent=LLMTenderAnalysisAgent(EmptyProvider()),
    )
    with TestClient(app) as client:
        authenticate_test_client(client)
        company_id, tender_id = create_company_and_tender(client)
        uploaded = upload_pdf(
            client,
            company_id,
            tender_id,
            make_pdf("The tender concerns the construction of a public building."),
        )
        document_id = uploaded.json()["id"]
        document_path = (
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/documents/{document_id}"
        )
        document = client.get(document_path).json()
        assert document["latest_analysis"]["no_requirements_reviewed_at"] is None
        assert document["latest_analysis"]["review_required"] is True

        invalid_confirmation = client.post(
            f"{document_path}/confirm-no-requirements",
            json={"confirmed": False},
        )
        assert invalid_confirmation.status_code == 422

        confirmation = client.post(
            f"{document_path}/confirm-no-requirements",
            json={"confirmed": True},
        )
        assert confirmation.status_code == 200
        analysis = confirmation.json()["latest_analysis"]
        assert analysis["no_requirements_reviewed_at"] is not None
        assert analysis["review_required"] is False
        assert client.get(
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements"
        ).json() == []


def test_invalid_llm_output_fails_analysis_without_persisting_requirements(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "tender_document_storage_dir", tmp_path / "private")

    class HallucinatingProvider:
        def generate_structured(
            self,
            *,
            system_prompt: str,
            user_prompt: str,
            response_model: type[BaseModel],
        ) -> object:
            return {
                "requirements": [
                    {
                        "category": "financial",
                        "original_wording": "Minimum turnover: INR 50 lakh.",
                        "source_page": 1,
                    }
                ]
            }

    app = create_app(
        session_factory,
        tender_analysis_agent=LLMTenderAnalysisAgent(HallucinatingProvider()),
    )
    with TestClient(app) as llm_client:
        authenticate_test_client(llm_client)
        company_id, tender_id = create_company_and_tender(llm_client)
        uploaded = upload_pdf(
            llm_client,
            company_id,
            tender_id,
            make_pdf("The tender concerns public road maintenance."),
        )
        assert uploaded.status_code == 202
        document_id = uploaded.json()["id"]
        document = llm_client.get(
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/documents/{document_id}"
        ).json()

        assert document["extraction_status"] == "failed"
        assert document["latest_analysis"]["error_code"] == "invalid_llm_output"
        assert llm_client.get(
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements"
        ).json() == []


def test_requirement_edit_approval_rejection_and_verified_filter_are_scoped(
    client,
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "tender_document_storage_dir", tmp_path / "private")
    company_id, tender_id = create_company_and_tender(client)
    other_company_id, _ = create_company_and_tender(client, company_name="Other company")
    second_tender_response = client.post(
        f"/api/v1/companies/{company_id}/tenders",
        json={"title": "Another tender"},
    )
    assert second_tender_response.status_code == 201
    second_tender_id = second_tender_response.json()["id"]

    original_wording = "Minimum annual turnover shall be INR 50 lakh."
    uploaded = upload_pdf(
        client,
        company_id,
        tender_id,
        make_pdf(
            f"{original_wording}\n"
            "Bid submission deadline: 30 June 2026."
        ),
    )
    assert uploaded.status_code == 202
    requirements_url = (
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements"
    )
    candidates = client.get(requirements_url).json()
    financial = next(item for item in candidates if item["category"] == "financial")
    deadline = next(item for item in candidates if item["category"] == "deadline")
    assert financial["source_document"] == "tender.pdf"
    assert financial["source_page"] == 1
    assert financial["review_status"] == "pending"

    edit_url = f"{requirements_url}/{financial['id']}"
    edited_wording = "Annual turnover must be at least INR 50 lakh."
    edited = client.patch(edit_url, json={"reviewed_wording": edited_wording})
    assert edited.status_code == 200
    assert edited.json()["original_wording"] == original_wording
    assert edited.json()["reviewed_wording"] == edited_wording
    assert edited.json()["source_document"] == "tender.pdf"
    assert edited.json()["source_page"] == 1
    assert edited.json()["review_status"] == "pending"
    assert client.patch(edit_url, json={"reviewed_wording": "  "}).status_code == 422

    assert client.patch(
        f"/api/v1/companies/{company_id}/tenders/{second_tender_id}/requirements/"
        f"{financial['id']}",
        json={"reviewed_wording": "Cross-tender edit"},
    ).status_code == 404
    assert client.post(
        f"/api/v1/companies/{other_company_id}/tenders/{tender_id}/requirements/"
        f"{financial['id']}/review",
        json={"decision": "approved"},
    ).status_code == 404

    approved_url = f"{requirements_url}/{financial['id']}/review"
    approved = client.post(approved_url, json={"decision": "approved"})
    assert approved.status_code == 200
    assert approved.json()["review_status"] == "approved"
    assert approved.json()["reviewed_at"] is not None
    assert approved.json()["reviewed_wording"] == edited_wording
    assert client.patch(
        edit_url,
        json={"reviewed_wording": "Cannot edit after review."},
    ).status_code == 409
    assert client.post(approved_url, json={"decision": "unknown"}).status_code == 422

    rejected = client.post(
        f"{requirements_url}/{deadline['id']}/review",
        json={"decision": "rejected"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["review_status"] == "rejected"

    all_requirements = client.get(requirements_url).json()
    assert {item["review_status"] for item in all_requirements} == {
        "approved",
        "rejected",
    }
    verified = client.get(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/verified-requirements"
    )
    assert verified.status_code == 200
    assert [item["id"] for item in verified.json()] == [financial["id"]]

    with session_factory() as session:
        saved_financial = session.get(TenderRequirement, UUID(financial["id"]))
        saved_deadline = session.get(TenderRequirement, UUID(deadline["id"]))
        assert saved_financial is not None
        assert saved_financial.original_wording == original_wording
        assert saved_financial.reviewed_wording == edited_wording
        assert saved_financial.review_status == "approved"
        assert saved_financial.reviewed_at is not None
        assert saved_deadline is not None
        assert saved_deadline.review_status == "rejected"
