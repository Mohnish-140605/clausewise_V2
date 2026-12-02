import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import fitz
from fastapi.testclient import TestClient
from tests.conftest import authenticate_test_client
from pydantic import BaseModel
from sqlalchemy import select

from app.agents.corrigendum_analysis import CorrigendumAnalysisAgent
from app.core.config import settings
from app.main import create_app
from app.models.compliance import ComplianceAssessment, ComplianceAssessmentItem
from app.models.job import Job
from app.models.tender import (
    TenderAnalysisRun,
    TenderDocument,
    TenderRequirement,
    TenderRequirementChange,
)


def make_pdf(*pages: str) -> bytes:
    document = fitz.open()
    for text in pages:
        page = document.new_page()
        if text:
            page.insert_textbox(fitz.Rect(50, 50, 550, 780), text, fontsize=11)
    content = document.tobytes()
    document.close()
    return content


def create_company_and_tender(client: TestClient, name: str = "Corrigendum Company") -> tuple[str, str]:
    company = client.post("/api/v1/companies", json={"name": name})
    assert company.status_code == 201
    company_id = company.json()["id"]
    tender = client.post(
        f"/api/v1/companies/{company_id}/tenders",
        json={"title": "Road works tender"},
    )
    assert tender.status_code == 201
    return company_id, tender.json()["id"]


def upload_pdf(
    client: TestClient,
    company_id: str,
    tender_id: str,
    path: str,
    filename: str,
    content: bytes,
):
    return client.post(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/{path}",
        files={"file": (filename, content, "application/pdf")},
    )


class VersionedCorrigendumProvider:
    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type[BaseModel],
    ) -> object:
        prompt = json.loads(user_prompt)
        document_text = " ".join(
            page["text"] for page in prompt["corrigendum_pages"]
        )
        baseline = prompt["current_approved_requirements"]
        if "INR 75 lakh" in document_text:
            financial = next(item for item in baseline if item["category"] == "financial")
            return json.dumps(
                {
                    "changes": [
                        {
                            "category": "financial",
                            "change_type": "modified",
                            "baseline_version_id": financial["version_id"],
                            "source_wording": (
                                "Minimum annual turnover shall be INR 75 lakh. "
                                "The bidder must maintain annual turnover of at least INR 75 lakh."
                            ),
                            "amended_wording": "Minimum annual turnover shall be INR 75 lakh.",
                            "source_page": 1,
                        },
                        {
                            "category": "certificate",
                            "change_type": "added",
                            "baseline_version_id": None,
                            "source_wording": "Submit a valid GST certificate.",
                            "amended_wording": "Submit a valid GST certificate.",
                            "source_page": 1,
                        },
                    ]
                }
            )
        if "INR 1 crore" in document_text:
            financial = next(item for item in baseline if item["category"] == "financial")
            deadline = next(item for item in baseline if item["category"] == "deadline")
            return json.dumps(
                {
                    "changes": [
                        {
                            "category": "financial",
                            "change_type": "modified",
                            "baseline_version_id": financial["version_id"],
                            "source_wording": "Minimum annual turnover shall be INR 1 crore.",
                            "amended_wording": "Minimum annual turnover shall be INR 1 crore.",
                            "source_page": 1,
                        },
                        {
                            "category": "deadline",
                            "change_type": "removed",
                            "baseline_version_id": deadline["version_id"],
                            "source_wording": "The bid submission deadline is deleted.",
                            "amended_wording": None,
                            "source_page": 2,
                        },
                    ]
                }
            )
        return json.dumps({"changes": []})


class CorrectionScenarioProvider:
    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type[BaseModel],
    ) -> object:
        prompt = json.loads(user_prompt)
        document_text = " ".join(
            page["text"] for page in prompt["corrigendum_pages"]
        )
        if "Submit audited financial statements." in document_text:
            return json.dumps({"changes": []})
        baseline = prompt["current_approved_requirements"]
        financial = next(item for item in baseline if item["category"] == "financial")
        return json.dumps(
            {
                "changes": [
                    {
                        "category": "financial",
                        "change_type": "modified",
                        "baseline_version_id": financial["version_id"],
                        "source_wording": "Minimum annual turnover shall be INR 1 crore.",
                        "amended_wording": "Minimum annual turnover shall be INR 1 crore.",
                        "source_page": 1,
                    }
                ]
            }
        )


def make_test_app(session_factory, agent: CorrigendumAnalysisAgent):
    return create_app(
        session_factory,
        app_settings=settings.model_copy(update={"tender_llm_provider": "rule_based"}),
        corrigendum_analysis_agent=agent,
    )


def approve_original_requirements(client: TestClient, company_id: str, tender_id: str) -> dict[str, dict]:
    base_url = f"/api/v1/companies/{company_id}/tenders/{tender_id}"
    original = upload_pdf(
        client,
        company_id,
        tender_id,
        "documents",
        "original.pdf",
        make_pdf(
            "Minimum annual turnover shall be INR 50 lakh.\n"
            "Bid submission deadline: 30 June 2026."
        ),
    )
    assert original.status_code == 202
    requirements = client.get(f"{base_url}/requirements").json()
    by_category = {item["category"]: item for item in requirements}
    for category in ("financial", "deadline"):
        reviewed = client.post(
            f"{base_url}/requirements/{by_category[category]['id']}/review",
            json={"decision": "approved"},
        )
        assert reviewed.status_code == 200
    return by_category


def test_approved_bundled_change_can_be_corrected_without_rewriting_history(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "tender_document_storage_dir", tmp_path / "private")
    app = make_test_app(
        session_factory,
        CorrigendumAnalysisAgent(CorrectionScenarioProvider()),
    )
    with TestClient(app) as client:
        authenticate_test_client(client)
        company_id, tender_id = create_company_and_tender(client, "Correction Company")
        approve_original_requirements(client, company_id, tender_id)
        base_url = f"/api/v1/companies/{company_id}/tenders/{tender_id}"

        first_upload = upload_pdf(
            client,
            company_id,
            tender_id,
            "corrigenda",
            "corrigendum-1.pdf",
            make_pdf("Minimum annual turnover shall be INR 1 crore."),
        )
        assert first_upload.status_code == 202
        first_document_id = first_upload.json()["id"]
        first_changes_url = f"{base_url}/corrigenda/{first_document_id}/changes"
        first_change = client.get(first_changes_url).json()[0]
        assert client.post(
            f"{first_changes_url}/{first_change['id']}/review",
            json={"decision": "approved"},
        ).status_code == 200

        source_text = (
            "Minimum annual turnover shall be INR 1 crore.\n"
            "Submit audited financial statements.\n"
            "All eligibility conditions must be satisfied."
        )
        second_upload = upload_pdf(
            client,
            company_id,
            tender_id,
            "corrigenda",
            "corrigendum-2.pdf",
            make_pdf(source_text),
        )
        assert second_upload.status_code == 202
        second_document_id = second_upload.json()["id"]
        with session_factory() as session:
            corrigendum_document = session.get(
                TenderDocument,
                UUID(second_document_id),
            )
            assert corrigendum_document is not None
            analysis_run = session.scalar(
                select(TenderAnalysisRun).where(
                    TenderAnalysisRun.document_id == UUID(second_document_id)
                )
            )
            assert analysis_run is not None
            approved_baseline = session.scalar(
                select(TenderRequirementChange).where(
                    TenderRequirementChange.id == UUID(first_change["id"])
                )
            )
            assert approved_baseline is not None
            parent_id = UUID(int=1)
            parent = TenderRequirementChange(
                id=parent_id,
                company_id=UUID(company_id),
                tender_id=UUID(tender_id),
                corrigendum_document_id=UUID(second_document_id),
                analysis_run_id=analysis_run.id,
                category="financial",
                change_type="modified",
                lineage_id=approved_baseline.lineage_id,
                baseline_requirement_id=None,
                baseline_change_id=approved_baseline.id,
                original_wording="Minimum annual turnover shall be INR 1 crore.",
                original_source_document_id=UUID(first_document_id),
                original_source_page=1,
                amended_wording=(
                    "Minimum annual turnover shall be INR 1 crore. "
                    "Submit audited financial statements. "
                    "All eligibility conditions must be satisfied."
                ),
                source_wording="Minimum annual turnover shall be INR 1 crore.",
                source_page=1,
                change_key="f" * 64,
                review_status="approved",
                reviewed_at=datetime.now(UTC),
            )
            session.add(parent)
            session.flush()
            assessments = [
                ComplianceAssessment(
                    id=UUID(int=assessment_number),
                    company_id=UUID(company_id),
                    tender_id=UUID(tender_id),
                    outcome="requires_review",
                    result_count=1,
                )
                for assessment_number in (2, 3)
            ]
            session.add_all(assessments)
            session.flush()
            session.add_all(
                [
                    ComplianceAssessmentItem(
                        id=UUID(int=assessment_number + 10),
                        company_id=UUID(company_id),
                        assessment_id=assessment.id,
                        ordinal=0,
                        requirement_version_id=parent.id,
                        requirement_version_kind="change",
                        requirement_lineage_id=parent.lineage_id,
                        category=parent.category,
                        requirement_wording=parent.amended_wording,
                        requirement_source_document_id=parent.corrigendum_document_id,
                        requirement_source_document="corrigendum-2.pdf",
                        requirement_source_page=1,
                        requirement_source_wording=parent.source_wording,
                        source_support_status="insufficient",
                        outcome="requires_review",
                        comparison="Source support is insufficient.",
                        explanation="Historical assessment snapshot.",
                        evidence_snapshot=[{"value": "original snapshot"}],
                    )
                    for assessment_number, assessment in zip((2, 3), assessments, strict=True)
                ]
            )
            parent_snapshot = (
                parent.amended_wording,
                parent.source_wording,
                parent.source_page,
                parent.reviewed_at.replace(tzinfo=None) if parent.reviewed_at else None,
            )
            session.commit()

        second_changes_url = f"{base_url}/corrigenda/{second_document_id}/changes"
        assert [
            item["id"] for item in client.get(second_changes_url).json()
        ] == [str(parent_id)]
        latest_before = client.get(f"{base_url}/latest-requirements").json()
        assert next(item for item in latest_before if item["category"] == "financial")[
            "wording"
        ] == "Minimum annual turnover shall be INR 1 crore."
        assert all("audited" not in item["wording"] for item in latest_before)
        assert all("eligibility conditions" not in item["wording"] for item in latest_before)

        invalid_bundle = client.post(
            f"{second_changes_url}/{parent_id}/corrections",
            json={
                "category": "supporting_document",
                "change_type": "added",
                "wording": (
                    "Submit audited financial statements. "
                    "All eligibility conditions must be satisfied."
                ),
                "source_wording": (
                    "Submit audited financial statements. "
                    "All eligibility conditions must be satisfied."
                ),
                "source_page": 1,
            },
        )
        assert invalid_bundle.status_code == 422
        unsupported_quote = client.post(
            f"{second_changes_url}/{parent_id}/corrections",
            json={
                "category": "supporting_document",
                "change_type": "added",
                "wording": "Submit audited accounts.",
                "source_wording": "Submit audited accounts.",
                "source_page": 1,
            },
        )
        assert unsupported_quote.status_code == 422

        corrections = [
            {
                "category": "supporting_document",
                "change_type": "added",
                "wording": "Submit audited financial statements.",
                "source_wording": "Submit audited financial statements.",
                "source_page": 1,
            },
            {
                "category": "eligibility",
                "change_type": "added",
                "wording": "All eligibility conditions must be satisfied.",
                "source_wording": "All eligibility conditions must be satisfied.",
                "source_page": 1,
            },
        ]
        correction_responses = [
            client.post(
                f"{second_changes_url}/{parent_id}/corrections",
                json=correction,
            )
            for correction in corrections
        ]
        assert [response.status_code for response in correction_responses] == [201, 201]
        correction_records = [response.json() for response in correction_responses]
        assert all(item["review_status"] == "pending" for item in correction_records)
        assert all(item["correction_of_change_id"] == str(parent_id) for item in correction_records)
        assert client.get(f"{base_url}/latest-requirements").json() == latest_before

        rejected_correction = client.post(
            f"{second_changes_url}/{correction_records[1]['id']}/review",
            json={"decision": "rejected"},
        )
        assert rejected_correction.status_code == 200
        assert rejected_correction.json()["review_status"] == "rejected"
        retry_response = client.post(
            f"{second_changes_url}/{parent_id}/corrections",
            json=corrections[1],
        )
        assert retry_response.status_code == 201
        retried_correction = retry_response.json()
        assert retried_correction["id"] != correction_records[1]["id"]
        assert retried_correction["review_status"] == "pending"
        assert client.get(f"{base_url}/latest-requirements").json() == latest_before

        first_correction_url = (
            f"{second_changes_url}/{correction_records[0]['id']}/review"
        )
        assert client.post(
            first_correction_url,
            json={"decision": "approved"},
        ).status_code == 200
        assert client.post(
            f"{second_changes_url}/{retried_correction['id']}/review",
            json={"decision": "approved"},
        ).status_code == 200

        latest_after = client.get(f"{base_url}/latest-requirements").json()
        latest_wordings = {item["wording"] for item in latest_after}
        assert "Minimum annual turnover shall be INR 1 crore." in latest_wordings
        assert "Submit audited financial statements." in latest_wordings
        assert "All eligibility conditions must be satisfied." in latest_wordings

        with session_factory() as session:
            unchanged_parent = session.get(TenderRequirementChange, parent_id)
            assert unchanged_parent is not None
            assert (
                unchanged_parent.amended_wording,
                unchanged_parent.source_wording,
                unchanged_parent.source_page,
                unchanged_parent.reviewed_at,
            ) == parent_snapshot
            saved_assessments = list(
                session.scalars(
                    select(ComplianceAssessment)
                    .where(ComplianceAssessment.tender_id == UUID(tender_id))
                    .order_by(ComplianceAssessment.id)
                )
            )
            assert {item.id for item in saved_assessments} == {UUID(int=2), UUID(int=3)}
            saved_items = list(
                session.scalars(
                    select(ComplianceAssessmentItem)
                    .where(
                        ComplianceAssessmentItem.assessment_id.in_(
                            [assessment.id for assessment in assessments]
                        )
                    )
                )
            )
            assert len(saved_items) == 2
            assert all(
                item.requirement_wording == parent_snapshot[0]
                and item.evidence_snapshot == [{"value": "original snapshot"}]
                and item.source_support_status == "insufficient"
                for item in saved_items
            )


def test_corrigenda_are_versioned_reviewed_and_company_scoped(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "tender_document_storage_dir", tmp_path / "private")
    app = make_test_app(
        session_factory,
        CorrigendumAnalysisAgent(VersionedCorrigendumProvider()),
    )
    with TestClient(app) as client:
        authenticate_test_client(client)
        company_id, tender_id = create_company_and_tender(client)
        original = approve_original_requirements(client, company_id, tender_id)
        base_url = f"/api/v1/companies/{company_id}/tenders/{tender_id}"

        baseline = client.get(f"{base_url}/latest-requirements").json()
        assert {item["category"] for item in baseline} == {"financial", "deadline"}
        assert next(item for item in baseline if item["category"] == "financial")["wording"] == (
            "Minimum annual turnover shall be INR 50 lakh."
        )

        first_upload = upload_pdf(
            client,
            company_id,
            tender_id,
            "corrigenda",
            "corrigendum-1.pdf",
            make_pdf(
                "Minimum annual turnover shall be INR 75 lakh.\n"
                "The bidder must maintain annual turnover of at least INR 75 lakh.\n"
                "Submit a valid GST certificate."
            ),
        )
        assert first_upload.status_code == 202
        first_document_id = first_upload.json()["id"]
        first_document = next(
            item
            for item in client.get(f"{base_url}/corrigenda").json()
            if item["id"] == first_document_id
        )
        assert first_document["document_kind"] == "corrigendum"
        assert first_document["sequence_number"] == 1
        assert first_document["extraction_status"] == "completed"
        first_changes_url = f"{base_url}/corrigenda/{first_document['id']}/changes"
        first_changes = client.get(first_changes_url).json()
        assert {item["change_type"] for item in first_changes} == {"modified", "added"}
        financial_change = next(item for item in first_changes if item["category"] == "financial")
        added_change = next(item for item in first_changes if item["change_type"] == "added")
        assert financial_change["review_status"] == "pending"
        assert financial_change["original_wording"] == original["financial"]["original_wording"]
        assert financial_change["original_source_document"] == "original.pdf"
        assert financial_change["original_source_page"] == 1
        assert financial_change["source_document"] == "corrigendum-1.pdf"
        assert financial_change["source_page"] == 1
        assert added_change["original_wording"] is None

        still_original = client.get(f"{base_url}/latest-requirements").json()
        assert len(still_original) == 2
        assert next(item for item in still_original if item["category"] == "financial")["wording"] == (
            "Minimum annual turnover shall be INR 50 lakh."
        )

        second_upload = upload_pdf(
            client,
            company_id,
            tender_id,
            "corrigenda",
            "corrigendum-2.pdf",
            make_pdf(
                "Minimum annual turnover shall be INR 1 crore.",
                "The bid submission deadline is deleted.",
            ),
        )
        second_document_id = second_upload.json()["id"]
        second_document = next(
            item
            for item in client.get(f"{base_url}/corrigenda").json()
            if item["id"] == second_document_id
        )
        assert second_document["sequence_number"] == 2
        assert second_document["extraction_status"] == "failed"
        assert (
            second_document["latest_analysis"]["error_code"]
            == "previous_corrigendum_unresolved"
        )

        edit_url = f"{first_changes_url}/{financial_change['id']}"
        edited_wording = "The bidder must maintain annual turnover of at least INR 75 lakh."
        edited = client.patch(edit_url, json={"reviewed_wording": edited_wording})
        assert edited.status_code == 200
        assert edited.json()["original_wording"] == financial_change["original_wording"]
        assert edited.json()["source_page"] == financial_change["source_page"]
        assert edited.json()["review_status"] == "pending"
        assert client.post(
            f"{first_changes_url}/{financial_change['id']}/review",
            json={"decision": "approved"},
        ).status_code == 200
        rejected = client.post(
            f"{first_changes_url}/{added_change['id']}/review",
            json={"decision": "rejected"},
        )
        assert rejected.status_code == 200
        assert rejected.json()["review_status"] == "rejected"

        after_first_approval = client.get(f"{base_url}/latest-requirements").json()
        assert len(after_first_approval) == 2
        financial_latest = next(
            item for item in after_first_approval if item["category"] == "financial"
        )
        assert financial_latest["wording"] == edited_wording
        assert financial_latest["version_number"] == 2
        assert financial_latest["source_document"] == "corrigendum-1.pdf"
        assert not any(item["category"] == "certificate" for item in after_first_approval)

        retried = client.post(
            f"{base_url}/corrigenda/{second_document_id}/retry",
        )
        assert retried.status_code == 202
        retried_document = next(
            item
            for item in client.get(f"{base_url}/corrigenda").json()
            if item["id"] == second_document_id
        )
        assert retried_document["extraction_status"] == "completed"
        second_changes_url = f"{base_url}/corrigenda/{second_document_id}/changes"
        second_changes = client.get(second_changes_url).json()
        amended_financial = next(item for item in second_changes if item["category"] == "financial")
        removed_deadline = next(item for item in second_changes if item["change_type"] == "removed")
        assert amended_financial["original_wording"] == edited_wording
        assert amended_financial["original_source_document"] == "corrigendum-1.pdf"
        assert amended_financial["source_document"] == "corrigendum-2.pdf"
        assert amended_financial["source_page"] == 1
        assert removed_deadline["original_source_document"] == "original.pdf"
        assert removed_deadline["original_source_page"] == 1
        assert removed_deadline["source_page"] == 2

        before_second_approval = client.get(f"{base_url}/latest-requirements").json()
        assert next(item for item in before_second_approval if item["category"] == "financial")[
            "wording"
        ] == edited_wording
        assert any(item["category"] == "deadline" for item in before_second_approval)

        assert client.post(
            f"{second_changes_url}/{amended_financial['id']}/review",
            json={"decision": "approved"},
        ).status_code == 200
        assert client.post(
            f"{second_changes_url}/{removed_deadline['id']}/review",
            json={"decision": "approved"},
        ).status_code == 200
        latest = client.get(f"{base_url}/latest-requirements").json()
        assert len(latest) == 1
        assert latest[0]["category"] == "financial"
        assert latest[0]["wording"] == "Minimum annual turnover shall be INR 1 crore."
        assert latest[0]["version_number"] == 3
        assert latest[0]["source_document"] == "corrigendum-2.pdf"

        history = client.get(f"{base_url}/requirement-history").json()
        assert [item["corrigendum_sequence"] for item in history] == [1, 1, 2, 2]
        assert {item["review_status"] for item in history} == {"approved", "rejected"}
        assert history[1]["reviewed_at"] is not None
        assert history[1]["source_document"] == "corrigendum-1.pdf"

        other_company_id, _ = create_company_and_tender(client, "Isolated company")
        assert client.get(
            f"/api/v1/companies/{other_company_id}/tenders/{tender_id}/requirement-history"
        ).status_code == 404
        assert client.get(
            f"/api/v1/companies/{other_company_id}/tenders/{tender_id}/corrigenda/"
            f"{first_document['id']}/changes"
        ).status_code == 404

        with session_factory() as session:
            original_records = list(
                session.scalars(
                    select(TenderRequirement).where(
                        TenderRequirement.tender_id == UUID(tender_id)
                    )
                )
            )
            assert len(original_records) == 2
            assert all(item.review_status == "approved" for item in original_records)
            assert len(
                list(
                    session.scalars(
                        select(TenderRequirementChange).where(
                            TenderRequirementChange.tender_id == UUID(tender_id)
                        )
                    )
                )
            ) == 4
            docs = list(
                session.scalars(
                    select(TenderDocument).where(TenderDocument.tender_id == UUID(tender_id))
                )
            )
            assert [item.sequence_number for item in docs] == [0, 1, 2]


def test_corrigendum_upload_validation_and_provider_failures_are_visible(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "tender_document_storage_dir", tmp_path / "private")

    class InvalidProvider:
        def __init__(self) -> None:
            self.calls = 0

        def generate_structured(
            self,
            *,
            system_prompt: str,
            user_prompt: str,
            response_model: type[BaseModel],
        ) -> object:
            baseline = json.loads(user_prompt)["current_approved_requirements"]
            invalid_version_id = str(UUID(int=0))
            assert invalid_version_id not in {
                item["version_id"] for item in baseline
            }
            self.calls += 1
            return json.dumps(
                {
                    "changes": [
                        {
                            "category": "financial",
                            "change_type": "modified",
                            "baseline_version_id": invalid_version_id,
                            "source_wording": "Minimum annual turnover shall be INR 75 lakh.",
                            "amended_wording": "Minimum annual turnover shall be INR 75 lakh.",
                            "source_page": 1,
                        }
                    ]
                }
            )

    provider = InvalidProvider()
    app = make_test_app(session_factory, CorrigendumAnalysisAgent(provider))
    with TestClient(app) as client:
        authenticate_test_client(client)
        company_id, tender_id = create_company_and_tender(client)
        approve_original_requirements(client, company_id, tender_id)
        base_url = f"/api/v1/companies/{company_id}/tenders/{tender_id}"
        url = f"{base_url}/corrigenda"

        wrong_extension = client.post(
            url,
            files={"file": ("amendment.txt", b"%PDF-1.7", "application/pdf")},
        )
        assert wrong_extension.status_code == 415
        wrong_signature = upload_pdf(
            client,
            company_id,
            tender_id,
            "corrigenda",
            "not-a-pdf.pdf",
            b"not a PDF",
        )
        assert wrong_signature.status_code == 415

        monkeypatch.setattr(settings, "tender_upload_max_bytes", 32)
        oversized = upload_pdf(
            client,
            company_id,
            tender_id,
            "corrigenda",
            "large.pdf",
            b"%PDF-" + b"x" * 40,
        )
        assert oversized.status_code == 413
        assert client.get(f"{base_url}/corrigenda").json() == []

        monkeypatch.setattr(settings, "tender_upload_max_bytes", 25 * 1024 * 1024)
        uploaded = upload_pdf(
            client,
            company_id,
            tender_id,
            "corrigenda",
            "invalid-output.pdf",
            make_pdf("Minimum annual turnover shall be INR 75 lakh."),
        )
        assert uploaded.status_code == 202
        document_id = uploaded.json()["id"]
        document = next(
            item
            for item in client.get(f"{base_url}/corrigenda").json()
            if item["id"] == document_id
        )
        assert document["extraction_status"] == "failed"
        assert document["latest_analysis"]["error_code"] == "invalid_llm_output"
        assert provider.calls == 2
        assert client.get(f"{base_url}/corrigenda/{document['id']}/changes").json() == []
        assert client.post(f"{base_url}/corrigenda/{document['id']}/retry").status_code == 202
        retried_document = next(
            item
            for item in client.get(f"{base_url}/corrigenda").json()
            if item["id"] == document_id
        )
        assert retried_document["extraction_status"] == "failed"
        assert provider.calls == 4

        with session_factory() as session:
            jobs = list(
                session.scalars(
                    select(Job).where(
                        Job.company_id == UUID(company_id),
                        Job.job_type == "tender.analyze_corrigendum",
                    )
                )
            )
            runs = list(
                session.scalars(
                    select(TenderAnalysisRun).where(
                        TenderAnalysisRun.tender_id == UUID(tender_id),
                        TenderAnalysisRun.document_id == UUID(document_id),
                    )
                )
            )
            assert len(jobs) == 2
            assert len(runs) == 2
            requirements = list(
                session.scalars(
                    select(TenderRequirement).where(
                        TenderRequirement.tender_id == UUID(tender_id)
                    )
                )
            )
            assert len(requirements) == 2
            assert all(item.review_status == "approved" for item in requirements)
            assert list(
                session.scalars(
                    select(TenderRequirementChange).where(
                        TenderRequirementChange.tender_id == UUID(tender_id)
                    )
                )
            ) == []


def test_corrigendum_upload_requires_an_approved_original_baseline(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "tender_document_storage_dir", tmp_path / "private")

    class UnusedProvider:
        def generate_structured(
            self,
            *,
            system_prompt: str,
            user_prompt: str,
            response_model: type[BaseModel],
        ) -> object:
            raise AssertionError("The LLM must not run without an approved baseline.")

    app = make_test_app(session_factory, CorrigendumAnalysisAgent(UnusedProvider()))
    with TestClient(app) as client:
        authenticate_test_client(client)
        company_id, tender_id = create_company_and_tender(client)
        base_url = f"/api/v1/companies/{company_id}/tenders/{tender_id}"
        original = upload_pdf(
            client,
            company_id,
            tender_id,
            "documents",
            "original.pdf",
            make_pdf("General project description without requirement clauses."),
        )
        assert original.status_code == 202
        original_document = client.get(
            f"{base_url}/documents/{original.json()['id']}"
        )
        assert original_document.json()["extraction_status"] == "completed"

        rejected = upload_pdf(
            client,
            company_id,
            tender_id,
            "corrigenda",
            "corrigendum.pdf",
            make_pdf("Minimum turnover is amended to INR 1 crore."),
        )
        assert rejected.status_code == 409
        assert rejected.json()["code"] == "no_approved_baseline"
        assert "Approve at least one original tender requirement" in rejected.json()["detail"]
        assert client.get(f"{base_url}/corrigenda").json() == []
