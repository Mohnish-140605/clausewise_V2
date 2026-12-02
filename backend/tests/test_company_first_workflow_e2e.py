import json
from datetime import datetime

import fitz
from fastapi.testclient import TestClient
from tests.conftest import authenticate_test_client
from pydantic import BaseModel

from app.agents.company_evidence import CompanyEvidenceAgent
from app.agents.corrigendum_analysis import CorrigendumAnalysisAgent
from app.core.config import settings
from app.main import create_app

COMPANY_EVIDENCE_WORDING = "Annual turnover was INR 3 crore for FY 2025-26."
ORIGINAL_REQUIREMENT = "Minimum annual turnover shall be INR 2 crore."
CORRIGENDUM_REQUIREMENT = "Minimum annual turnover shall be INR 2.5 crore."


def make_demo_pdf(*paragraphs: str) -> bytes:
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_textbox(
        fitz.Rect(50, 50, 550, 780),
        "\n\n".join(paragraphs),
        fontsize=11,
    )
    content = pdf.tobytes()
    pdf.close()
    return content


class DemoStructuredProvider:
    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type[BaseModel],
    ) -> object:
        payload = json.loads(user_prompt)
        if response_model.__name__ == "CompanyEvidenceResponse":
            page_text = payload["pages"][0]["text"]
            assert COMPANY_EVIDENCE_WORDING in page_text
            return {
                "evidence": [
                    {
                        "category": "financial",
                        "extracted_value": "INR 3 crore",
                        "financial_year": "FY 2025-26",
                        "validity_period": None,
                        "source_wording": COMPANY_EVIDENCE_WORDING,
                        "source_page": 1,
                        "extraction_status": "explicit",
                    }
                ]
            }

        if response_model.__name__ == "CorrigendumInterpretationResponse":
            page_text = payload["corrigendum_pages"][0]["text"]
            assert CORRIGENDUM_REQUIREMENT in page_text
            baseline = next(
                item
                for item in payload["current_approved_requirements"]
                if item["category"] == "financial"
            )
            return json.dumps(
                {
                    "changes": [
                        {
                            "category": "financial",
                            "change_type": "modified",
                            "baseline_version_id": baseline["version_id"],
                            "source_wording": CORRIGENDUM_REQUIREMENT,
                            "amended_wording": CORRIGENDUM_REQUIREMENT,
                            "source_page": 1,
                        }
                    ]
                }
            )

        raise AssertionError(f"Unexpected structured response model: {response_model.__name__}")


def build_demo_app(session_factory, tmp_path, provider: DemoStructuredProvider):
    app_settings = settings.model_copy(
        update={
            "tender_llm_provider": "rule_based",
            "tender_document_storage_dir": tmp_path / "tender-documents",
            "company_document_storage_dir": tmp_path / "company-documents",
            "workflow_checkpoint_db_path": tmp_path / "workflow-checkpoints.sqlite",
        }
    )
    return create_app(
        session_factory,
        app_settings=app_settings,
        corrigendum_analysis_agent=CorrigendumAnalysisAgent(provider),
        company_evidence_agent=CompanyEvidenceAgent(provider),
    )


def test_company_first_workflow_runs_through_review_assessment_and_restart(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    tender_storage = tmp_path / "tender-documents"
    company_storage = tmp_path / "company-documents"
    monkeypatch.setattr(settings, "tender_document_storage_dir", tender_storage)
    monkeypatch.setattr(settings, "company_document_storage_dir", company_storage)
    provider = DemoStructuredProvider()
    app = build_demo_app(session_factory, tmp_path, provider)

    with TestClient(app) as client:
        authenticate_test_client(client)
        company_response = client.post(
            "/api/v1/companies",
            json={"name": "DEMO ONLY - Isolated E2E Company"},
        )
        assert company_response.status_code == 201, company_response.text
        company_id = company_response.json()["id"]

        company_upload = client.post(
            f"/api/v1/companies/{company_id}/documents",
            files={
                "file": (
                    "DEMO-ONLY-company-evidence.pdf",
                    make_demo_pdf(
                        "DEMO ONLY - Company evidence for isolated end-to-end testing.",
                        COMPANY_EVIDENCE_WORDING,
                    ),
                    "application/pdf",
                )
            },
        )
        assert company_upload.status_code == 202, company_upload.text
        company_document_id = company_upload.json()["id"]
        company_documents = client.get(
            f"/api/v1/companies/{company_id}/documents"
        ).json()
        company_document = next(
            item for item in company_documents if item["id"] == company_document_id
        )
        assert company_document["extraction_status"] == "completed"
        assert company_document["job_status"] == "completed"

        evidence = client.get(f"/api/v1/companies/{company_id}/evidence").json()
        assert len(evidence) == 1
        candidate = evidence[0]
        assert candidate["review_status"] == "pending"
        assert candidate["source_document"] == "DEMO-ONLY-company-evidence.pdf"
        assert candidate["source_page"] == 1
        edited_evidence = client.patch(
            f"/api/v1/companies/{company_id}/evidence/{candidate['id']}",
            json={"reviewed_value": "INR 3 crore"},
        )
        assert edited_evidence.status_code == 200, edited_evidence.text
        approved_evidence = client.post(
            f"/api/v1/companies/{company_id}/evidence/{candidate['id']}/review",
            json={"decision": "approved"},
        )
        assert approved_evidence.status_code == 200, approved_evidence.text
        assert approved_evidence.json()["review_status"] == "approved"
        verified_evidence = client.get(
            f"/api/v1/companies/{company_id}/verified-evidence"
        ).json()
        assert [item["id"] for item in verified_evidence] == [candidate["id"]]

        tender_response = client.post(
            f"/api/v1/companies/{company_id}/tenders",
            json={
                "title": "DEMO ONLY - Isolated E2E Tender",
                "tender_number": "DEMO-E2E-001",
                "procuring_entity": "DEMO ONLY - Test Procuring Entity",
            },
        )
        assert tender_response.status_code == 201, tender_response.text
        tender_id = tender_response.json()["id"]
        base_url = f"/api/v1/companies/{company_id}/tenders/{tender_id}"

        original_upload = client.post(
            f"{base_url}/documents",
            files={
                "file": (
                    "DEMO-ONLY-original-tender.pdf",
                    make_demo_pdf(
                        "DEMO ONLY - Original tender for isolated end-to-end testing.",
                        ORIGINAL_REQUIREMENT,
                    ),
                    "application/pdf",
                )
            },
        )
        assert original_upload.status_code == 202, original_upload.text
        original_document_id = original_upload.json()["id"]
        original = client.get(
            f"{base_url}/documents/{original_document_id}"
        ).json()
        assert original["extraction_status"] == "completed"
        assert original["latest_analysis"]["status"] == "completed"
        original_candidates = client.get(f"{base_url}/requirements").json()
        assert len(original_candidates) == 1
        original_candidate = original_candidates[0]
        assert original_candidate["original_wording"] == ORIGINAL_REQUIREMENT
        assert original_candidate["source_page"] == 1
        assert original_candidate["review_status"] == "pending"
        approved_requirement = client.post(
            f"{base_url}/requirements/{original_candidate['id']}/review",
            json={"decision": "approved"},
        )
        assert approved_requirement.status_code == 200, approved_requirement.text
        assert approved_requirement.json()["review_status"] == "approved"
        assert client.get(f"{base_url}/latest-requirements").json()[0]["wording"] == (
            ORIGINAL_REQUIREMENT
        )

        corrigendum_upload = client.post(
            f"{base_url}/corrigenda",
            files={
                "file": (
                    "DEMO-ONLY-corrigendum-1.pdf",
                    make_demo_pdf(
                        "DEMO ONLY - First corrigendum for isolated end-to-end testing.",
                        CORRIGENDUM_REQUIREMENT,
                    ),
                    "application/pdf",
                )
            },
        )
        assert corrigendum_upload.status_code == 202, corrigendum_upload.text
        corrigendum_id = corrigendum_upload.json()["id"]
        corrigenda = client.get(f"{base_url}/corrigenda").json()
        corrigendum = next(item for item in corrigenda if item["id"] == corrigendum_id)
        assert corrigendum["sequence_number"] == 1
        assert corrigendum["extraction_status"] == "completed", (
            corrigendum["latest_analysis"].get("error_code"),
            corrigendum["latest_analysis"].get("error_message"),
        )
        changes_url = f"{base_url}/corrigenda/{corrigendum_id}/changes"
        changes = client.get(changes_url).json()
        assert len(changes) == 1
        change = changes[0]
        assert change["change_type"] == "modified"
        assert change["review_status"] == "pending"
        assert change["source_document"] == "DEMO-ONLY-corrigendum-1.pdf"
        assert change["source_page"] == 1
        assert change["original_wording"] == ORIGINAL_REQUIREMENT
        assert client.get(f"{base_url}/latest-requirements").json()[0]["wording"] == (
            ORIGINAL_REQUIREMENT
        )
        approved_change = client.post(
            f"{changes_url}/{change['id']}/review",
            json={"decision": "approved"},
        )
        assert approved_change.status_code == 200, approved_change.text
        assert approved_change.json()["review_status"] == "approved"
        latest_requirement = client.get(f"{base_url}/latest-requirements").json()[0]
        assert latest_requirement["wording"] == CORRIGENDUM_REQUIREMENT
        assert latest_requirement["version_number"] == 2
        assert latest_requirement["source_support_status"] == "verified"
        requirement_history = client.get(f"{base_url}/requirement-history").json()
        assert len(requirement_history) == 1
        assert requirement_history[0]["review_status"] == "approved"
        assert requirement_history[0]["amended_wording"] == CORRIGENDUM_REQUIREMENT

        workflow_response = client.post(
            f"{base_url}/workflows",
            json={
                "idempotency_key": "demo-only-isolated-company-first-e2e",
                "company_document_ids": [company_document_id],
            },
        )
        assert workflow_response.status_code == 202, workflow_response.text
        workflow_id = workflow_response.json()["id"]
        workflow = client.get(f"{base_url}/workflows/{workflow_id}").json()
        assert workflow["status"] == "completed"
        assert workflow["completed_at"] is not None
        assert {
            "original_analysis",
            "original_review",
            "corrigendum_1_analysis",
            "corrigendum_1_review",
            "evidence_1_extraction",
            "evidence_1_review",
            "source_validation",
            "compliance_assessment",
        }.issubset(set(workflow["completed_stages"]))
        event_types = [event["event_type"] for event in workflow["events"]]
        assert event_types[0] == "workflow_created"
        assert event_types[-1] == "workflow_completed"
        assert "stage_started" in event_types
        assert "stage_completed" in event_types
        assert len({event["id"] for event in workflow["events"]}) == len(workflow["events"])
        assert workflow["events"] == sorted(
            workflow["events"],
            key=lambda event: (
                datetime.fromisoformat(event["created_at"]),
                event["id"],
            ),
        )

        assessment_response = client.get(
            f"{base_url}/assessments/{workflow['assessment_id']}"
        )
        assert assessment_response.status_code == 200, assessment_response.text
        assessment = assessment_response.json()
        assert assessment["outcome"] == "compliant"
        assert assessment["result_count"] == 1
        assert len(assessment["results"]) == 1
        result = assessment["results"][0]
        assert result["requirement_version_kind"] == "change"
        assert result["requirement_wording"] == CORRIGENDUM_REQUIREMENT
        assert result["requirement_source_document"] == "DEMO-ONLY-corrigendum-1.pdf"
        assert result["requirement_source_page"] == 1
        assert result["source_support_status"] == "verified"
        assert len(result["evidence_considered"]) == 1
        cited_evidence = result["evidence_considered"][0]
        assert cited_evidence["evidence_id"] == candidate["id"]
        assert cited_evidence["source_document"] == "DEMO-ONLY-company-evidence.pdf"
        assert cited_evidence["source_page"] == 1

    restarted_app = build_demo_app(session_factory, tmp_path, provider)
    with TestClient(restarted_app) as restarted_client:
        authenticate_test_client(restarted_client)
        restored_workflow = restarted_client.get(
            f"{base_url}/workflows/{workflow_id}"
        ).json()
        assert restored_workflow["status"] == "completed"
        assert [event["id"] for event in restored_workflow["events"]] == [
            event["id"] for event in workflow["events"]
        ]
        assessment_id = workflow["assessment_id"]
        restored_assessment = restarted_client.get(
            f"{base_url}/assessments/{assessment_id}"
        ).json()
        assert restored_assessment["results"][0]["evidence_considered"][0]["evidence_id"] == (
            candidate["id"]
        )
