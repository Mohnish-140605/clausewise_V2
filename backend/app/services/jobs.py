from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import ApplicationError
from app.models.company import Company
from app.models.job import Job
from app.repositories.job import JobRepository


class JobService:
    def __init__(self, session: Session, company_id: UUID) -> None:
        self.session = session
        self.company_id = company_id
        self.repository = JobRepository(session, company_id)

    def enqueue(
        self,
        *,
        job_type: str,
        payload: dict[str, Any],
        idempotency_key: str | None = None,
        max_attempts: int = 3,
    ) -> Job:
        if self.session.get(Company, self.company_id) is None:
            raise ApplicationError(404, "company_not_found", "Not found", "Company not found.")
        if idempotency_key:
            existing = self.repository.get_by_idempotency_key(idempotency_key)
            if existing is not None:
                if existing.job_type != job_type or existing.payload != payload:
                    raise ApplicationError(
                        409,
                        "idempotency_conflict",
                        "Conflict",
                        "The idempotency key was already used for a different job.",
                    )
                return existing
        job = Job(
            company_id=self.company_id,
            job_type=job_type,
            payload=payload,
            idempotency_key=idempotency_key,
            max_attempts=max_attempts,
        )
        self.session.add(job)
        self.session.flush()
        return job

    def get_job(self, job_id: UUID) -> Job:
        job = self.repository.get(job_id)
        if job is None:
            raise ApplicationError(404, "job_not_found", "Not found", "Job not found.")
        return job

    def claim_next(self) -> Job | None:
        candidate_id = self.session.scalar(
            select(Job.id)
            .where(Job.company_id == self.company_id, Job.status == "pending")
            .order_by(Job.created_at, Job.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if candidate_id is None:
            return None

        result = self.session.execute(
            update(Job)
            .where(
                Job.id == candidate_id,
                Job.company_id == self.company_id,
                Job.status == "pending",
            )
            .values(
                status="processing",
                attempts=Job.attempts + 1,
                started_at=datetime.now(UTC),
                error_code=None,
            )
        )
        if result.rowcount != 1:
            return None
        return self.session.get(Job, candidate_id)

    def claim(self, job_id: UUID, *, job_type: str) -> Job | None:
        result = self.session.execute(
            update(Job)
            .where(
                Job.id == job_id,
                Job.company_id == self.company_id,
                Job.job_type == job_type,
                Job.status == "pending",
                Job.attempts < Job.max_attempts,
            )
            .values(
                status="processing",
                attempts=Job.attempts + 1,
                started_at=datetime.now(UTC),
                error_code=None,
            )
        )
        if result.rowcount != 1:
            return None
        return self.session.get(Job, job_id)

    def complete(self, job_id: UUID, result: dict[str, Any]) -> Job:
        job = self.get_job(job_id)
        self._require_processing(job)
        job.status = "completed"
        job.result = result
        job.error_code = None
        job.completed_at = datetime.now(UTC)
        self.session.flush()
        return job

    def fail(self, job_id: UUID, error_code: str, *, retryable: bool = True) -> Job:
        job = self.get_job(job_id)
        self._require_processing(job)
        job.error_code = error_code
        job.status = (
            "pending" if retryable and job.attempts < job.max_attempts else "failed"
        )
        job.completed_at = datetime.now(UTC) if job.status == "failed" else None
        self.session.flush()
        return job

    @staticmethod
    def _require_processing(job: Job) -> None:
        if job.status != "processing":
            raise ApplicationError(
                409,
                "invalid_job_transition",
                "Conflict",
                "Only a processing job can be completed or failed.",
            )
