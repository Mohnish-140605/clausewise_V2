from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.company import Company


class CompanyRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list(self) -> list[Company]:
        return list(self.session.scalars(select(Company).order_by(Company.name, Company.id)))

    def get(self, company_id: UUID) -> Company | None:
        return self.session.get(Company, company_id)

    def add(self, company: Company) -> Company:
        self.session.add(company)
        self.session.flush()
        return company
