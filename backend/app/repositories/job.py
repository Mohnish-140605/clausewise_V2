from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.job import Job


class JobRepository:
    def __init__(self, session: Session, company_id: UUID) -> None:
        self.session = session
        self.company_id = company_id

    def get(self, job_id: UUID) -> Job | None:
        return self.session.scalar(
            select(Job).where(Job.id == job_id, Job.company_id == self.company_id)
        )

    def get_by_idempotency_key(self, key: str) -> Job | None:
        return self.session.scalar(
            select(Job).where(
                Job.company_id == self.company_id,
                Job.idempotency_key == key,
            )
        )
