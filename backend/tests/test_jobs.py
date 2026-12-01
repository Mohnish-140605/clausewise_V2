from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.core.errors import ApplicationError
from app.models.company import Company
from app.services.jobs import JobService


def create_company(session: Session) -> Company:
    company = Company(name="Job Test Company")
    session.add(company)
    session.commit()
    return company


def test_job_idempotency_and_state_transitions(session_factory) -> None:
    with session_factory() as session:
        company = create_company(session)
        service = JobService(session, company.id)
        job = service.enqueue(
            job_type="foundation.test",
            payload={"source": "test"},
            idempotency_key="same-request",
        )
        session.commit()

        duplicate = service.enqueue(
            job_type="foundation.test",
            payload={"source": "test"},
            idempotency_key="same-request",
        )
        assert duplicate.id == job.id

        claimed = service.claim_next()
        assert claimed is not None
        assert claimed.status == "processing"
        assert claimed.attempts == 1
        service.complete(job.id, {"ok": True})
        session.commit()
        assert service.get_job(job.id).status == "completed"


def test_failed_job_retries_then_becomes_terminal(session_factory) -> None:
    with session_factory() as session:
        company = create_company(session)
        service = JobService(session, company.id)
        job = service.enqueue(job_type="foundation.test", payload={}, max_attempts=2)
        session.commit()

        assert service.claim_next() is not None
        service.fail(job.id, "temporary_failure")
        session.commit()
        assert service.get_job(job.id).status == "pending"

        assert service.claim_next() is not None
        failed = service.fail(job.id, "temporary_failure")
        session.commit()
        assert failed.status == "failed"
        assert failed.attempts == 2


def test_idempotency_conflict_and_invalid_transition(session_factory) -> None:
    with session_factory() as session:
        company = create_company(session)
        service = JobService(session, company.id)
        job = service.enqueue(
            job_type="first",
            payload={},
            idempotency_key="shared-key",
        )
        session.commit()

        with pytest.raises(ApplicationError) as conflict:
            service.enqueue(
                job_type="different",
                payload={},
                idempotency_key="shared-key",
            )
        assert conflict.value.status_code == 409

        with pytest.raises(ApplicationError) as invalid:
            service.complete(job.id, {})
        assert invalid.value.code == "invalid_job_transition"

        with pytest.raises(ApplicationError) as wrong_company:
            JobService(session, uuid4()).get_job(job.id)
        assert wrong_company.value.status_code == 404
