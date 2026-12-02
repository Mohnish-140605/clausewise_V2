from contextvars import Context
from datetime import UTC, datetime, timedelta
from threading import Event, Thread, enumerate as active_threads
from time import sleep
from types import SimpleNamespace
from uuid import UUID, uuid4

import fitz
import pytest
from fastapi.testclient import TestClient
from tests.conftest import authenticate_test_client
from sqlalchemy import select, update

from app.core.config import settings
from app.main import create_app
from app.models.company import Company
from app.models.company_evidence import CompanyDocument, CompanyEvidence, CompanyEvidenceRun
from app.models.job import Job
from app.models.tender import (
    Tender,
    TenderAnalysisRun,
    TenderDocument,
    TenderRequirement,
    TenderRequirementChange,
)
from app.models.workflow import WorkflowEvent, WorkflowRun
from app.services.company_evidence import COMPANY_EVIDENCE_JOB_TYPE
from app.services.corrigenda import CORRIGENDUM_ANALYSIS_JOB_TYPE
from app.services.tender_analysis import TENDER_ANALYSIS_JOB_TYPE
from app.storage.tender_documents import TenderDocumentStorage
from app.workflows.tender_compliance import (
    WorkflowStageError,
    resume_workflows_for_job,
)


def create_completed_tender(
    session_factory,
    *,
    pending_requirement: bool = False,
) -> tuple[UUID, UUID, UUID]:
    company_id, tender_id = uuid4(), uuid4()
    document_id, job_id, run_id, requirement_id = uuid4(), uuid4(), uuid4(), uuid4()
    with session_factory() as session:
        company = Company(id=company_id, name="Workflow Test Company")
        tender = Tender(id=tender_id, company_id=company_id, title="Workflow tender")
        document = TenderDocument(
            id=document_id,
            company_id=company_id,
            tender_id=tender_id,
            document_kind="original",
            sequence_number=0,
            original_filename="original.pdf",
            storage_key=f"{company_id}/{document_id}.pdf",
            sha256="a" * 64,
            size_bytes=100,
            content_type="application/pdf",
            extraction_status="completed",
            page_count=1,
            current_job_id=job_id,
        )
        job = Job(
            id=job_id,
            company_id=company_id,
            job_type=TENDER_ANALYSIS_JOB_TYPE,
            status="completed",
            payload={"document_id": str(document_id)},
            idempotency_key=f"workflow-test:{job_id}",
        )
        session.add_all([company, tender, document, job])
        session.flush()
        session.add(
            TenderAnalysisRun(
                id=run_id,
                company_id=company_id,
                tender_id=tender_id,
                document_id=document_id,
                job_id=job_id,
                status="completed",
                findings=[],
                page_count=1,
                review_required=False,
            )
        )
        session.flush()
        session.add(
            TenderRequirement(
                id=requirement_id,
                company_id=company_id,
                tender_id=tender_id,
                document_id=document_id,
                analysis_run_id=run_id,
                category="financial",
                original_wording="Minimum annual turnover shall be INR 50 lakh.",
                source_page=1,
                content_hash="b" * 64,
                extraction_method="rule_based",
                review_status="pending" if pending_requirement else "approved",
            )
        )
        session.commit()
    return company_id, tender_id, requirement_id


def add_no_change_corrigenda(
    session_factory,
    company_id: UUID,
    tender_id: UUID,
) -> tuple[UUID, UUID]:
    document_ids = (uuid4(), uuid4())
    with session_factory() as session:
        for sequence_number, document_id in enumerate(document_ids, start=1):
            job_id, run_id = uuid4(), uuid4()
            session.add(
                Job(
                    id=job_id,
                    company_id=company_id,
                    job_type=CORRIGENDUM_ANALYSIS_JOB_TYPE,
                    status="completed",
                    payload={"document_id": str(document_id)},
                    idempotency_key=f"workflow-corrigendum:{job_id}",
                )
            )
            session.add(
                TenderDocument(
                    id=document_id,
                    company_id=company_id,
                    tender_id=tender_id,
                    document_kind="corrigendum",
                    sequence_number=sequence_number,
                    original_filename=f"corrigendum-{sequence_number}.pdf",
                    storage_key=f"{company_id}/{document_id}.pdf",
                    sha256=str(sequence_number) * 64,
                    size_bytes=100,
                    content_type="application/pdf",
                    extraction_status="completed",
                    page_count=1,
                    current_job_id=job_id,
                )
            )
            session.flush()
            session.add(
                TenderAnalysisRun(
                    id=run_id,
                    company_id=company_id,
                    tender_id=tender_id,
                    document_id=document_id,
                    job_id=job_id,
                    status="completed",
                    findings=[],
                    page_count=1,
                    review_required=False,
                )
            )
        session.commit()
    return document_ids


def add_pending_company_evidence(
    session_factory,
    company_id: UUID,
) -> tuple[UUID, UUID]:
    document_id, job_id, run_id, evidence_id = uuid4(), uuid4(), uuid4(), uuid4()
    value = "Annual turnover INR 75 lakh"
    with session_factory() as session:
        session.add(
            Job(
                id=job_id,
                company_id=company_id,
                job_type=COMPANY_EVIDENCE_JOB_TYPE,
                status="completed",
                payload={"document_id": str(document_id)},
                idempotency_key=f"workflow-evidence:{job_id}",
            )
        )
        session.flush()
        session.add(
            CompanyDocument(
                id=document_id,
                company_id=company_id,
                original_filename="company-financials.pdf",
                storage_key=f"{company_id}/{document_id}.pdf",
                sha256="d" * 64,
                size_bytes=100,
                content_type="application/pdf",
                extraction_status="completed",
                page_count=1,
                current_job_id=job_id,
            )
        )
        session.flush()
        session.add(
            CompanyEvidenceRun(
                id=run_id,
                company_id=company_id,
                document_id=document_id,
                job_id=job_id,
                status="completed",
                evidence_count=1,
                page_count=1,
            )
        )
        session.flush()
        session.add(
            CompanyEvidence(
                id=evidence_id,
                company_id=company_id,
                document_id=document_id,
                run_id=run_id,
                category="financial",
                extracted_value=value,
                financial_year="2024-25",
                source_wording=value,
                source_page=1,
                extraction_status="explicit",
                content_hash="e" * 64,
                review_status="pending",
            )
        )
        session.commit()
    return document_id, evidence_id


def add_pending_corrigendum_change(
    session_factory,
    company_id: UUID,
    tender_id: UUID,
    original_requirement_id: UUID,
) -> tuple[UUID, UUID]:
    document_id, job_id, run_id, change_id = uuid4(), uuid4(), uuid4(), uuid4()
    amended_wording = "Minimum annual turnover shall be INR 75 lakh."
    with session_factory() as session:
        original = session.get(TenderRequirement, original_requirement_id)
        assert original is not None
        session.add(
            Job(
                id=job_id,
                company_id=company_id,
                job_type=CORRIGENDUM_ANALYSIS_JOB_TYPE,
                status="completed",
                payload={"document_id": str(document_id)},
                idempotency_key=f"workflow-change:{job_id}",
            )
        )
        session.add(
            TenderDocument(
                id=document_id,
                company_id=company_id,
                tender_id=tender_id,
                document_kind="corrigendum",
                sequence_number=1,
                original_filename="corrigendum.pdf",
                storage_key=f"{company_id}/{document_id}.pdf",
                sha256="f" * 64,
                size_bytes=100,
                content_type="application/pdf",
                extraction_status="completed",
                page_count=1,
                current_job_id=job_id,
            )
        )
        session.flush()
        session.add(
            TenderAnalysisRun(
                id=run_id,
                company_id=company_id,
                tender_id=tender_id,
                document_id=document_id,
                job_id=job_id,
                status="completed",
                findings=[],
                page_count=1,
                review_required=False,
            )
        )
        session.flush()
        session.add(
            TenderRequirementChange(
                id=change_id,
                company_id=company_id,
                tender_id=tender_id,
                corrigendum_document_id=document_id,
                analysis_run_id=run_id,
                category="financial",
                change_type="modified",
                lineage_id=original.id,
                baseline_requirement_id=original.id,
                baseline_change_id=None,
                original_wording=original.original_wording,
                original_source_document_id=original.document_id,
                original_source_page=original.source_page,
                amended_wording=amended_wording,
                source_wording=amended_wording,
                source_page=1,
                change_key="1" * 64,
                review_status="pending",
            )
        )
        session.commit()
    return document_id, change_id


def add_failed_corrigendum(
    session_factory,
    company_id: UUID,
    tender_id: UUID,
) -> UUID:
    document_id, job_id = uuid4(), uuid4()
    with session_factory() as session:
        session.add(
            Job(
                id=job_id,
                company_id=company_id,
                job_type=CORRIGENDUM_ANALYSIS_JOB_TYPE,
                status="failed",
                payload={"document_id": str(document_id)},
                idempotency_key=f"workflow-failed-corrigendum:{job_id}",
                error_code="simulated_processing_failure",
            )
        )
        session.add(
            TenderDocument(
                id=document_id,
                company_id=company_id,
                tender_id=tender_id,
                document_kind="corrigendum",
                sequence_number=1,
                original_filename="retry-corrigendum.pdf",
                storage_key=f"{company_id}/{document_id}.pdf",
                sha256="9" * 64,
                size_bytes=100,
                content_type="application/pdf",
                extraction_status="failed",
                extraction_error="Simulated failure",
                current_job_id=job_id,
            )
        )
        session.commit()
    return document_id


def workflow_path(company_id: UUID, tender_id: UUID) -> str:
    return f"/api/v1/companies/{company_id}/tenders/{tender_id}/workflows"


def add_workflow_run(
    session_factory,
    company_id: UUID,
    tender_id: UUID,
    *,
    status: str = "queued",
    lock_token: str | None = None,
    lease_expires_at: datetime | None = None,
) -> UUID:
    workflow_id = uuid4()
    with session_factory() as session:
        session.add(
            WorkflowRun(
                id=workflow_id,
                company_id=company_id,
                tender_id=tender_id,
                thread_id=str(uuid4()),
                idempotency_key=f"test-{workflow_id}",
                input_fingerprint="0" * 64,
                active_key=uuid4().hex[:16],
                status=status,
                current_stage="validate",
                lock_token=lock_token,
                lease_expires_at=lease_expires_at,
                corrigendum_document_ids=[],
                selected_company_document_ids=[],
                completed_stages=[],
            )
        )
        session.commit()
    return workflow_id


def workflow_test_settings(tmp_path):
    return settings.model_copy(
        update={
            "tender_llm_provider": "rule_based",
            "tender_document_storage_dir": tmp_path / "tender-documents",
            "company_document_storage_dir": tmp_path / "company-documents",
            "workflow_checkpoint_db_path": tmp_path / "workflow-checkpoints.sqlite",
        }
    )


def test_workflow_persists_and_idempotent_start_does_not_duplicate_assessment(
    client: TestClient,
    session_factory,
) -> None:
    company_id, tender_id, _ = create_completed_tender(session_factory)
    path = workflow_path(company_id, tender_id)
    request = {"idempotency_key": "workflow-test-key", "company_document_ids": []}

    first = client.post(path, json=request)
    assert first.status_code == 202
    workflow_id = first.json()["id"]
    current = client.get(f"{path}/{workflow_id}")
    assert current.status_code == 200
    assert current.json()["status"] == "completed"
    assert current.json()["assessment_id"] is not None
    assert "workflow_created" in [event["event_type"] for event in current.json()["events"]]

    repeated = client.post(path, json=request)
    assert repeated.status_code == 202
    assert repeated.json()["id"] == workflow_id
    assessments = client.get(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/assessments"
    )
    assert len(assessments.json()) == 1


def test_workflow_processes_an_unanalyzed_original_and_waits_for_review(
    client: TestClient,
    session_factory,
) -> None:
    company_id, tender_id = uuid4(), uuid4()
    document_id, job_id = uuid4(), uuid4()
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_textbox(
        fitz.Rect(50, 50, 550, 780),
        "Minimum annual turnover shall be INR 50 lakh.",
        fontsize=12,
    )
    content = pdf.tobytes()
    pdf.close()
    storage = TenderDocumentStorage(
        client.app.state.workflow_runner.settings.tender_document_storage_dir
    )
    storage_key = storage.save(company_id, tender_id, document_id, content)

    with session_factory() as session:
        session.add_all(
            [
                Company(id=company_id, name="Unanalyzed Tender Company"),
                Tender(id=tender_id, company_id=company_id, title="New tender"),
            ]
        )
        session.flush()
        job = Job(
            id=job_id,
            company_id=company_id,
            job_type=TENDER_ANALYSIS_JOB_TYPE,
            status="pending",
            payload={"document_id": str(document_id)},
            idempotency_key=f"unanalyzed-tender:{job_id}",
        )
        session.add(job)
        session.flush()
        session.add(
            TenderDocument(
                id=document_id,
                company_id=company_id,
                tender_id=tender_id,
                document_kind="original",
                sequence_number=0,
                original_filename="new-tender.pdf",
                storage_key=storage_key,
                sha256="2" * 64,
                size_bytes=len(content),
                content_type="application/pdf",
                extraction_status="pending",
                current_job_id=job_id,
            )
        )
        session.commit()

    path = workflow_path(company_id, tender_id)
    started = client.post(
        path,
        json={"idempotency_key": "process-original", "company_document_ids": []},
    )
    workflow_id = started.json()["id"]
    waiting = client.get(f"{path}/{workflow_id}").json()
    assert waiting["status"] == "waiting_for_review"
    assert waiting["waiting_for"] == "requirement_review"
    requirements = client.get(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements"
    ).json()
    assert len(requirements) == 1
    assert requirements[0]["original_wording"] == (
        "Minimum annual turnover shall be INR 50 lakh."
    )
    assert requirements[0]["source_page"] == 1

    reviewed = client.post(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements/"
        f"{requirements[0]['id']}/review",
        json={"decision": "approved"},
    )
    assert reviewed.status_code == 200
    completed = client.get(f"{path}/{workflow_id}").json()
    assert completed["status"] == "completed"
    assessment = client.get(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/assessments/"
        f"{completed['assessment_id']}"
    ).json()
    assert assessment["outcome"] == "insufficient_evidence"


def test_workflow_pauses_for_requirement_review_then_resumes(
    client: TestClient,
    session_factory,
) -> None:
    company_id, tender_id, requirement_id = create_completed_tender(
        session_factory,
        pending_requirement=True,
    )
    path = workflow_path(company_id, tender_id)
    started = client.post(
        path,
        json={"idempotency_key": "requirement-review", "company_document_ids": []},
    )
    assert started.status_code == 202
    workflow_id = started.json()["id"]

    paused = client.get(f"{path}/{workflow_id}").json()
    assert paused["status"] == "waiting_for_review"
    assert paused["waiting_for"] == "requirement_review"
    duplicate_start = client.post(
        path,
        json={"idempotency_key": "requirement-review-duplicate", "company_document_ids": []},
    )
    assert duplicate_start.status_code == 202
    assert duplicate_start.json()["id"] == workflow_id
    assert client.get(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/assessments"
    ).json() == []

    reviewed = client.post(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements/{requirement_id}/review",
        json={"decision": "approved"},
    )
    assert reviewed.status_code == 200
    completed = client.get(f"{path}/{workflow_id}").json()
    assert completed["status"] == "completed"
    assert completed["assessment_id"] is not None
    review_event = next(
        event
        for event in completed["events"]
        if event["event_type"] == "workflow_resume_requested"
        and event["details"].get("source") == "human_review"
    )
    assert review_event["details"]["decision"] == "approved"


def test_paused_workflow_remains_paused_after_restart(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    company_id, tender_id, requirement_id = create_completed_tender(
        session_factory,
        pending_requirement=True,
    )
    app_settings = settings.model_copy(
        update={
            "tender_llm_provider": "rule_based",
            "tender_document_storage_dir": tmp_path / "tender-documents",
            "company_document_storage_dir": tmp_path / "company-documents",
            "workflow_checkpoint_db_path": tmp_path / "persistent-checkpoints.sqlite",
        }
    )
    monkeypatch.setattr("app.main.WORKFLOW_RECOVERY_INTERVAL_SECONDS", 0.01)
    path = workflow_path(company_id, tender_id)
    with TestClient(
        create_app(session_factory, app_settings=app_settings)
    ) as first_client:
        authenticate_test_client(first_client)
        started = first_client.post(
            path,
            json={"idempotency_key": "persistent-checkpoint", "company_document_ids": []},
        )
        workflow_id = UUID(started.json()["id"])
        paused = first_client.get(f"{path}/{workflow_id}").json()
        for _ in range(100):
            if paused["status"] == "waiting_for_review":
                break
            sleep(0.01)
            paused = first_client.get(f"{path}/{workflow_id}").json()
        assert paused["status"] == "waiting_for_review", paused
    with session_factory() as session:
        paused_event_ids = list(
            session.scalars(
                select(WorkflowEvent.id).where(
                    WorkflowEvent.workflow_run_id == workflow_id
                )
            )
        )

    with TestClient(
        create_app(session_factory, app_settings=app_settings)
    ) as restored_client:
        authenticate_test_client(restored_client)
        sleep(0.05)
        recovered = restored_client.get(f"{path}/{workflow_id}").json()
        assert recovered["status"] == "waiting_for_review", recovered
        assert recovered["waiting_for"] == "requirement_review"
        with session_factory() as session:
            assert list(
                session.scalars(
                    select(WorkflowEvent.id).where(
                        WorkflowEvent.workflow_run_id == workflow_id
                    )
                )
            ) == paused_event_ids
        reviewed = restored_client.post(
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/requirements/"
            f"{requirement_id}/review",
            json={"decision": "approved"},
        )
        assert reviewed.status_code == 200
        completed = restored_client.get(f"{path}/{workflow_id}").json()
        assert completed["status"] == "completed"
        assert completed["assessment_id"] is not None


def test_expired_running_workflow_resumes_existing_checkpoint_after_restart(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    company_id, tender_id, _ = create_completed_tender(
        session_factory,
        pending_requirement=True,
    )
    app_settings = workflow_test_settings(tmp_path)
    monkeypatch.setattr("app.main.WORKFLOW_RECOVERY_INTERVAL_SECONDS", 0.01)
    path = workflow_path(company_id, tender_id)

    with TestClient(create_app(session_factory, app_settings=app_settings)) as first_client:
        authenticate_test_client(first_client)
        started = first_client.post(
            path,
            json={"idempotency_key": "expired-checkpoint-recovery", "company_document_ids": []},
        )
        workflow_id = UUID(started.json()["id"])
        runner = first_client.app.state.workflow_runner
        with session_factory() as session:
            run = session.get(WorkflowRun, workflow_id)
            assert run is not None
            thread_id = run.thread_id
        checkpoint = runner.graph.get_state({"configurable": {"thread_id": thread_id}})
        for _ in range(100):
            if checkpoint.values and any(task.interrupts for task in checkpoint.tasks):
                break
            sleep(0.01)
            checkpoint = runner.graph.get_state({"configurable": {"thread_id": thread_id}})
        assert checkpoint.values
        assert any(task.interrupts for task in checkpoint.tasks)
        with session_factory() as session:
            original_event_count = len(
                list(
                    session.scalars(
                        select(WorkflowEvent.id).where(
                            WorkflowEvent.workflow_run_id == workflow_id
                        )
                    )
                )
            )

    with session_factory() as session:
        run = session.get(WorkflowRun, workflow_id)
        assert run is not None
        run.status = "running"
        run.lock_token = str(uuid4())
        run.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        session.commit()

    with TestClient(create_app(session_factory, app_settings=app_settings)) as restored_client:
        authenticate_test_client(restored_client)
        recovered = restored_client.get(f"{path}/{workflow_id}").json()
        for _ in range(100):
            if recovered["status"] != "running":
                break
            sleep(0.01)
            recovered = restored_client.get(f"{path}/{workflow_id}").json()
        assert recovered["status"] == "waiting_for_review", recovered
        assert recovered["waiting_for"] == "requirement_review"
        assert restored_client.get(
            f"/api/v1/companies/{company_id}/tenders/{tender_id}/assessments"
        ).json() == []
        with session_factory() as session:
            recovered_events = list(
                session.scalars(
                    select(WorkflowEvent.id).where(
                        WorkflowEvent.workflow_run_id == workflow_id
                    )
                )
            )
            assert len(recovered_events) > original_event_count


def test_document_job_wait_remains_paused_until_explicit_resume(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    company_id, tender_id, _ = create_completed_tender(session_factory)
    app_settings = workflow_test_settings(tmp_path)
    monkeypatch.setattr("app.main.WORKFLOW_RECOVERY_INTERVAL_SECONDS", 0.01)
    with session_factory() as session:
        document = session.scalar(
            select(TenderDocument).where(
                TenderDocument.tender_id == tender_id,
                TenderDocument.document_kind == "original",
            )
        )
        assert document is not None
        job = session.get(Job, document.current_job_id)
        assert job is not None
        job_id = job.id
        job.status = "processing"
        job.started_at = None
        document.extraction_status = "pending"
        session.commit()

    path = workflow_path(company_id, tender_id)
    with TestClient(create_app(session_factory, app_settings=app_settings)) as test_client:
        authenticate_test_client(test_client)
        started = test_client.post(
            path,
            json={"idempotency_key": "document-job-wait", "company_document_ids": []},
        )
        workflow_id = UUID(started.json()["id"])
        paused = test_client.get(f"{path}/{workflow_id}").json()
        for _ in range(30):
            if paused["status"] not in ("queued", "running"):
                break
            sleep(0.05)
            paused = test_client.get(f"{path}/{workflow_id}").json()
        assert paused["status"] == "waiting_for_job"
        assert paused["waiting_for"] == "document_processing"
        with session_factory() as session:
            paused_event_ids = list(
                session.scalars(
                    select(WorkflowEvent.id).where(
                        WorkflowEvent.workflow_run_id == workflow_id
                    )
                )
            )

        sleep(0.05)
        still_paused = test_client.get(f"{path}/{workflow_id}").json()
        assert still_paused["status"] == "waiting_for_job"
        with session_factory() as session:
            assert list(
                session.scalars(
                    select(WorkflowEvent.id).where(
                        WorkflowEvent.workflow_run_id == workflow_id
                    )
                )
            ) == paused_event_ids

        with session_factory() as session:
            document = session.get(TenderDocument, document.id)
            job = session.get(Job, job_id)
            assert document is not None
            assert job is not None
            document.extraction_status = "completed"
            job.status = "completed"
            session.commit()
        resume_workflows_for_job(
            session_factory,
            test_client.app.state.workflow_runner,
            job_id,
        )
        resumed = test_client.get(f"{path}/{workflow_id}").json()
        assert resumed["status"] == "completed"


def test_workflow_confirms_corrigenda_without_changes_in_sequence(
    client: TestClient,
    session_factory,
) -> None:
    company_id, tender_id, _ = create_completed_tender(session_factory)
    first_document_id, second_document_id = add_no_change_corrigenda(
        session_factory,
        company_id,
        tender_id,
    )
    path = workflow_path(company_id, tender_id)
    started = client.post(
        path,
        json={"idempotency_key": "sequential-no-changes", "company_document_ids": []},
    )
    assert started.status_code == 202
    workflow_id = started.json()["id"]
    current = client.get(f"{path}/{workflow_id}").json()
    assert current["status"] == "waiting_for_review"
    assert current["waiting_for"] == "confirm_no_changes"
    assert current["waiting_document_id"] == str(first_document_id)

    confirm_url = (
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/corrigenda"
    )
    first_confirmation = client.post(
        f"{confirm_url}/{first_document_id}/confirm-no-changes",
        json={"confirmed": True},
    )
    assert first_confirmation.status_code == 200
    current = client.get(f"{path}/{workflow_id}").json()
    assert current["status"] == "waiting_for_review"
    assert current["waiting_for"] == "confirm_no_changes"
    assert current["waiting_document_id"] == str(second_document_id)

    second_confirmation = client.post(
        f"{confirm_url}/{second_document_id}/confirm-no-changes",
        json={"confirmed": True},
    )
    assert second_confirmation.status_code == 200
    completed = client.get(f"{path}/{workflow_id}").json()
    assert completed["status"] == "completed"
    assert completed["completed_stages"].count("corrigendum_1_review") == 1
    assert completed["completed_stages"].count("corrigendum_2_review") == 1


def test_workflow_pauses_for_corrigendum_change_review(
    client: TestClient,
    session_factory,
) -> None:
    company_id, tender_id, requirement_id = create_completed_tender(session_factory)
    document_id, change_id = add_pending_corrigendum_change(
        session_factory,
        company_id,
        tender_id,
        requirement_id,
    )
    path = workflow_path(company_id, tender_id)
    started = client.post(
        path,
        json={"idempotency_key": "corrigendum-review", "company_document_ids": []},
    )
    assert started.status_code == 202
    workflow_id = started.json()["id"]
    paused = client.get(f"{path}/{workflow_id}").json()
    assert paused["status"] == "waiting_for_review"
    assert paused["waiting_for"] == "corrigendum_review"
    assert paused["waiting_document_id"] == str(document_id)

    reviewed = client.post(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/corrigenda/"
        f"{document_id}/changes/{change_id}/review",
        json={"decision": "approved"},
    )
    assert reviewed.status_code == 200
    completed = client.get(f"{path}/{workflow_id}").json()
    assert completed["status"] == "completed"
    assessment = client.get(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/assessments/"
        f"{completed['assessment_id']}"
    ).json()
    assert assessment["results"][0]["requirement_wording"] == (
        "Minimum annual turnover shall be INR 75 lakh."
    )


def test_workflow_pauses_for_company_evidence_review(
    client: TestClient,
    session_factory,
) -> None:
    company_id, tender_id, _ = create_completed_tender(session_factory)
    document_id, evidence_id = add_pending_company_evidence(session_factory, company_id)
    path = workflow_path(company_id, tender_id)
    started = client.post(
        path,
        json={
            "idempotency_key": "company-evidence-review",
            "company_document_ids": [str(document_id)],
        },
    )
    assert started.status_code == 202
    workflow_id = started.json()["id"]
    paused = client.get(f"{path}/{workflow_id}").json()
    assert paused["status"] == "waiting_for_review"
    assert paused["waiting_for"] == "evidence_review"
    assert paused["waiting_document_id"] == str(document_id)
    assert client.get(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/assessments"
    ).json() == []

    reviewed = client.post(
        f"/api/v1/companies/{company_id}/evidence/{evidence_id}/review",
        json={"decision": "approved"},
    )
    assert reviewed.status_code == 200
    completed = client.get(f"{path}/{workflow_id}").json()
    assert completed["status"] == "completed"
    assessment = client.get(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/assessments/"
        f"{completed['assessment_id']}"
    ).json()
    assert assessment["results"][0]["evidence_considered"][0]["evidence_id"] == str(evidence_id)


def test_failed_corrigendum_can_be_retried_from_its_checkpoint(
    client: TestClient,
    session_factory,
    monkeypatch,
) -> None:
    company_id, tender_id, _ = create_completed_tender(session_factory)
    document_id = add_failed_corrigendum(session_factory, company_id, tender_id)
    runner = client.app.state.workflow_runner
    processed: list[UUID] = []

    def complete_corrigendum_job(
        session_factory,
        company_id,
        tender_id,
        document_id,
        job_id,
        storage,
        *,
        max_pages,
        agent,
    ) -> None:
        processed.append(job_id)
        with session_factory() as session:
            document = session.get(TenderDocument, document_id)
            job = session.get(Job, job_id)
            assert document is not None
            assert job is not None
            document.extraction_status = "completed"
            document.extraction_error = None
            document.page_count = 1
            job.status = "completed"
            session.add(
                TenderAnalysisRun(
                    company_id=company_id,
                    tender_id=tender_id,
                    document_id=document_id,
                    job_id=job_id,
                    status="completed",
                    findings=[],
                    page_count=1,
                    review_required=False,
                )
            )
            session.commit()

    monkeypatch.setattr(
        "app.workflows.tender_compliance.run_corrigendum_analysis_job",
        complete_corrigendum_job,
    )
    path = workflow_path(company_id, tender_id)
    started = client.post(
        path,
        json={"idempotency_key": "retry-failed-stage", "company_document_ids": []},
    )
    workflow_id = started.json()["id"]
    failed = client.get(f"{path}/{workflow_id}").json()
    assert failed["status"] == "failed"
    assert failed["error_code"] == "simulated_processing_failure"
    assert failed["completed_at"] is not None
    assert processed == []

    retried = client.post(f"{path}/{workflow_id}/retry")
    assert retried.status_code == 202
    waiting = client.get(f"{path}/{workflow_id}").json()
    assert waiting["status"] == "waiting_for_review"
    assert waiting["waiting_for"] == "confirm_no_changes"
    assert waiting["completed_at"] is None
    assert len(processed) == 1

    confirmed = client.post(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/corrigenda/"
        f"{document_id}/confirm-no-changes",
        json={"confirmed": True},
    )
    assert confirmed.status_code == 200
    completed = client.get(f"{path}/{workflow_id}").json()
    assert completed["status"] == "completed"
    assert len(processed) == 1


def test_workflow_blocks_source_unsupported_approved_evidence(
    client: TestClient,
    session_factory,
) -> None:
    company_id, tender_id, _ = create_completed_tender(session_factory)
    _, evidence_id = add_pending_company_evidence(session_factory, company_id)
    with session_factory() as session:
        evidence = session.get(CompanyEvidence, evidence_id)
        assert evidence is not None
        evidence.review_status = "approved"
        evidence.reviewed_value = "Annual turnover INR 99 crore"
        session.commit()

    path = workflow_path(company_id, tender_id)
    started = client.post(
        path,
        json={"idempotency_key": "unsupported-source", "company_document_ids": []},
    )
    workflow = client.get(f"{path}/{started.json()['id']}").json()
    assert workflow["status"] == "failed"
    assert workflow["error_code"] == "unsupported_approved_evidence"
    assert client.get(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/assessments"
    ).json() == []


def test_workflow_is_scoped_to_company_and_tender(
    client: TestClient,
    session_factory,
) -> None:
    company_id, tender_id, _ = create_completed_tender(session_factory)
    other_company_id, _, _ = create_completed_tender(session_factory)
    path = workflow_path(company_id, tender_id)
    created = client.post(
        path,
        json={"idempotency_key": "scope-test", "company_document_ids": []},
    )
    assert created.status_code == 202

    other_path = workflow_path(other_company_id, tender_id)
    assert client.get(f"{other_path}/{created.json()['id']}").status_code == 404
    invalid_selection = client.post(
        path,
        json={
            "idempotency_key": "foreign-document",
            "company_document_ids": [str(uuid4())],
        },
    )
    assert invalid_selection.status_code == 404

    with session_factory() as session:
        run = session.get(WorkflowRun, UUID(created.json()["id"]))
        assert run is not None
        assert run.company_id == company_id
        assert run.tender_id == tender_id


def test_workflow_lease_renews_during_long_execution(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    company_id, tender_id, _ = create_completed_tender(session_factory)
    monkeypatch.setattr(
        "app.main.WORKFLOW_RECOVERY_INTERVAL_SECONDS",
        60,
    )
    monkeypatch.setattr(
        "app.workflows.tender_compliance.WORKFLOW_LEASE",
        timedelta(seconds=0.15),
    )
    monkeypatch.setattr(
        "app.workflows.tender_compliance.WORKFLOW_LEASE_RENEWAL_INTERVAL",
        timedelta(seconds=0.02),
    )
    entered, release = Event(), Event()
    invocations = []

    class BlockingGraph:
        def get_state(self, config):
            return SimpleNamespace(values={}, tasks=())

        def invoke(self, state, *, config):
            invocations.append(state)
            entered.set()
            assert release.wait(2)
            return {"__interrupt__": ["test-pause"]}

    with TestClient(
        create_app(
            session_factory,
            app_settings=workflow_test_settings(tmp_path),
        )
    ) as test_client:
        authenticate_test_client(test_client)
        runner = test_client.app.state.workflow_runner
        runner.graph = BlockingGraph()
        workflow_id = add_workflow_run(session_factory, company_id, tender_id)
        executor = Thread(
            target=runner.execute,
            args=(workflow_id,),
            kwargs={"mode": "start"},
        )
        executor.start()
        assert entered.wait(1)
        with session_factory() as session:
            run = session.get(WorkflowRun, workflow_id)
            assert run is not None
            initial_expiry = run.lease_expires_at

        sleep(0.18)
        with session_factory() as session:
            run = session.get(WorkflowRun, workflow_id)
            assert run is not None
            renewed_expiry = run.lease_expires_at
        assert initial_expiry is not None
        assert renewed_expiry is not None
        if renewed_expiry.tzinfo is None:
            renewed_expiry = renewed_expiry.replace(tzinfo=UTC)
        if initial_expiry.tzinfo is None:
            initial_expiry = initial_expiry.replace(tzinfo=UTC)
        assert renewed_expiry > initial_expiry

        runner.execute(workflow_id, mode="recover")
        assert len(invocations) == 1
        release.set()
        executor.join(2)
        assert not executor.is_alive()


@pytest.mark.parametrize("outcome", ["success", "interrupt", "failure"])
def test_workflow_heartbeat_stops_after_execution(
    client: TestClient,
    session_factory,
    monkeypatch,
    outcome: str,
) -> None:
    company_id, tender_id, _ = create_completed_tender(session_factory)
    monkeypatch.setattr("app.main.WORKFLOW_RECOVERY_INTERVAL_SECONDS", 60)
    runner = client.app.state.workflow_runner

    class OutcomeGraph:
        def get_state(self, config):
            return SimpleNamespace(values={}, tasks=())

        def invoke(self, state, *, config):
            if outcome == "failure":
                raise WorkflowStageError("simulated_failure", "Expected failure.")
            with session_factory() as session:
                run = session.get(WorkflowRun, workflow_id)
                assert run is not None
                if outcome == "success":
                    run.status = "completed"
                    run.completed_at = datetime.now(UTC)
                else:
                    run.status = "waiting_for_review"
                    run.waiting_for = "requirement_review"
                session.commit()
            return {"__interrupt__": ["test-pause"]} if outcome == "interrupt" else {}

    runner.graph = OutcomeGraph()
    workflow_id = add_workflow_run(session_factory, company_id, tender_id)
    runner.execute(workflow_id, mode="start")

    assert not any(
        thread.name == f"workflow-lease-{workflow_id}" and thread.is_alive()
        for thread in active_threads()
    )
    with session_factory() as session:
        run = session.get(WorkflowRun, workflow_id)
        assert run is not None
        if outcome == "success":
            assert run.status == "completed"
        elif outcome == "interrupt":
            assert run.status == "waiting_for_review"
        else:
            assert run.status == "failed"


def test_expired_running_workflow_recovers_without_restart(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    company_id, tender_id, _ = create_completed_tender(session_factory)
    monkeypatch.setattr("app.main.WORKFLOW_RECOVERY_INTERVAL_SECONDS", 0.01)
    recovered = Event()

    class RecoveryGraph:
        def get_state(self, config):
            return SimpleNamespace(values={}, tasks=())

        def invoke(self, state, *, config):
            with session_factory() as session:
                run = session.get(WorkflowRun, workflow_id)
                assert run is not None
                run.status = "waiting_for_review"
                run.waiting_for = "requirement_review"
                session.add(
                    WorkflowEvent(
                        company_id=company_id,
                        workflow_run_id=workflow_id,
                        event_type="workflow_paused",
                        stage="requirement_review",
                        details={},
                    )
                )
                session.commit()
            recovered.set()
            return {"__interrupt__": ["test-pause"]}

    with TestClient(
        create_app(
            session_factory,
            app_settings=workflow_test_settings(tmp_path),
        )
    ) as test_client:
        authenticate_test_client(test_client)
        test_client.app.state.workflow_runner.graph = RecoveryGraph()
        workflow_id = add_workflow_run(
            session_factory,
            company_id,
            tender_id,
            status="running",
            lock_token="expired-runner",
            lease_expires_at=datetime.now(UTC) - timedelta(seconds=1),
        )
        assert recovered.wait(2)

    with session_factory() as session:
        run = session.get(WorkflowRun, workflow_id)
        assert run is not None
        assert run.status == "waiting_for_review"
        assert run.lock_token is None


def test_workflow_recovery_skips_a_valid_lease(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    company_id, tender_id, _ = create_completed_tender(session_factory)
    monkeypatch.setattr("app.main.WORKFLOW_RECOVERY_INTERVAL_SECONDS", 0.01)
    invocations = []

    class RecordingGraph:
        def get_state(self, config):
            return SimpleNamespace(values={}, tasks=())

        def invoke(self, state, *, config):
            invocations.append(state)
            return {"__interrupt__": ["unexpected"]}

    with TestClient(
        create_app(
            session_factory,
            app_settings=workflow_test_settings(tmp_path),
        )
    ) as test_client:
        authenticate_test_client(test_client)
        runner = test_client.app.state.workflow_runner
        runner.graph = RecordingGraph()
        workflow_id = add_workflow_run(
            session_factory,
            company_id,
            tender_id,
            status="running",
            lock_token="valid-runner",
            lease_expires_at=datetime.now(UTC) + timedelta(minutes=5),
        )
        sleep(0.08)
        assert invocations == []
        with session_factory() as session:
            run = session.get(WorkflowRun, workflow_id)
            assert run is not None
            assert run.status == "running"
            assert run.lock_token == "valid-runner"


def test_concurrent_recovery_attempts_execute_workflow_once(
    session_factory,
    tmp_path,
    monkeypatch,
) -> None:
    company_id, tender_id, _ = create_completed_tender(session_factory)
    monkeypatch.setattr("app.main.WORKFLOW_RECOVERY_INTERVAL_SECONDS", 60)
    entered, release = Event(), Event()
    invocations = []

    class BlockingGraph:
        def get_state(self, config):
            return SimpleNamespace(values={}, tasks=())

        def invoke(self, state, *, config):
            invocations.append(state)
            entered.set()
            assert release.wait(2)
            return {"__interrupt__": ["test-pause"]}

    with TestClient(
        create_app(
            session_factory,
            app_settings=workflow_test_settings(tmp_path),
        )
    ) as test_client:
        authenticate_test_client(test_client)
        runner = test_client.app.state.workflow_runner
        runner.graph = BlockingGraph()
        workflow_id = add_workflow_run(
            session_factory,
            company_id,
            tender_id,
            status="running",
            lock_token="expired-runner",
            lease_expires_at=datetime.now(UTC) - timedelta(seconds=1),
        )
        first_executor = Thread(
            target=runner.execute,
            args=(workflow_id,),
            kwargs={"mode": "recover"},
        )
        first_executor.start()
        assert entered.wait(1)
        runner.execute(workflow_id, mode="recover")
        assert len(invocations) == 1
        release.set()
        first_executor.join(2)
        assert not first_executor.is_alive()


def test_stale_workflow_cannot_commit_after_lease_is_taken_over(
    client: TestClient,
    session_factory,
) -> None:
    company_id, tender_id, _ = create_completed_tender(session_factory)
    runner = client.app.state.workflow_runner
    takeover_errors = []
    replacement_token = str(uuid4())

    class StaleWorkerGraph:
        def get_state(self, config):
            return SimpleNamespace(values={}, tasks=())

        def invoke(self, state, *, config):
            with session_factory() as session:
                run = session.get(WorkflowRun, workflow_id)
                assert run is not None
                old_token = run.lock_token
                assert old_token is not None

            def take_over_lease() -> None:
                try:
                    now = datetime.now(UTC)
                    with session_factory() as session:
                        run = session.get(WorkflowRun, workflow_id)
                        assert run is not None
                        run.lease_expires_at = now - timedelta(seconds=1)
                        session.commit()
                    with session_factory() as session:
                        claimed = session.execute(
                            update(WorkflowRun)
                            .where(
                                WorkflowRun.id == workflow_id,
                                WorkflowRun.lock_token == old_token,
                                WorkflowRun.lease_expires_at < datetime.now(UTC),
                            )
                            .values(
                                lock_token=replacement_token,
                                lease_expires_at=datetime.now(UTC) + timedelta(minutes=30),
                            )
                        )
                        assert claimed.rowcount == 1
                        session.commit()
                except Exception as exc:
                    takeover_errors.append(exc)

            takeover = Thread(target=Context().run, args=(take_over_lease,))
            takeover.start()
            takeover.join(2)
            assert not takeover.is_alive()
            assert takeover_errors == []

            with session_factory() as session:
                run = session.get(WorkflowRun, workflow_id)
                assert run is not None
                run.current_stage = "stale_side_effect"
                session.add(
                    WorkflowEvent(
                        company_id=company_id,
                        workflow_run_id=workflow_id,
                        event_type="stale_side_effect",
                        stage="stale_side_effect",
                        details={},
                    )
                )
                session.commit()
            return {}

    runner.graph = StaleWorkerGraph()
    workflow_id = add_workflow_run(session_factory, company_id, tender_id)
    runner.execute(workflow_id, mode="start")

    with session_factory() as session:
        run = session.get(WorkflowRun, workflow_id)
        assert run is not None
        assert run.current_stage == "validate"
        assert run.lock_token == replacement_token
        assert session.scalar(
            select(WorkflowEvent.id).where(
                WorkflowEvent.workflow_run_id == workflow_id,
                WorkflowEvent.event_type == "stale_side_effect",
            )
        ) is None
