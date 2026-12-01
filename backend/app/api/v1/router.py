from fastapi import APIRouter

from app.api.v1.routes.companies import router as companies_router
from app.api.v1.routes.company_evidence import router as company_evidence_router
from app.api.v1.routes.compliance import router as compliance_router
from app.api.v1.routes.tenders import router as tenders_router
from app.api.v1.routes.workflows import router as workflows_router

router = APIRouter()
router.include_router(companies_router)
router.include_router(company_evidence_router)
router.include_router(tenders_router)
router.include_router(compliance_router)
router.include_router(workflows_router)
