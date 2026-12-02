from fastapi import APIRouter, Depends

from app.api.dependencies import require_company_member, require_company_reviewer
from app.api.v1.routes.auth import router as auth_router
from app.api.v1.routes.companies import router as companies_router
from app.api.v1.routes.company_evidence import router as company_evidence_router
from app.api.v1.routes.compliance import router as compliance_router
from app.api.v1.routes.system import router as system_router
from app.api.v1.routes.tenders import router as tenders_router
from app.api.v1.routes.workflows import router as workflows_router

router = APIRouter()
router.include_router(auth_router)
router.include_router(system_router)
router.include_router(companies_router)
router.include_router(
    company_evidence_router,
    dependencies=[Depends(require_company_member)],
)
router.include_router(
    tenders_router,
    dependencies=[Depends(require_company_member)],
)
router.include_router(
    compliance_router,
    dependencies=[Depends(require_company_member)],
)
router.include_router(
    workflows_router,
    dependencies=[Depends(require_company_member)],
)

# Explicit write-role guards are layered after membership checks at each route below.
