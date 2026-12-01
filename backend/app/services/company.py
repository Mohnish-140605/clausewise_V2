from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import ApplicationError
from app.models.company import Company
from app.repositories.company import CompanyRepository
from app.schemas.company import CompanyCreate


class CompanyService:
    def __init__(self, session: Session) -> None:
        self.repository = CompanyRepository(session)

    def list_companies(self) -> list[Company]:
        return self.repository.list()

    def get_company(self, company_id: UUID) -> Company:
        company = self.repository.get(company_id)
        if company is None:
            raise ApplicationError(404, "company_not_found", "Not found", "Company not found.")
        return company

    def create_company(self, data: CompanyCreate) -> Company:
        company = Company(
            name=data.name,
            industry=data.industry,
            registration_number=data.registration_number,
            website=str(data.website) if data.website else None,
        )
        return self.repository.add(company)
