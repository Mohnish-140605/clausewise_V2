from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_session, require_company_reviewer
from app.models.workflow import WorkflowEvent, WorkflowRun
from app.schemas.workflow import WorkflowRunRead, WorkflowStart
from app.services.workflows import WorkflowRunService

router = APIRouter(
    prefix="/companies/{company_id}/tenders/{tender_id}/workflows",
    tags=["workflows"],
)


@router.post("", response_model=WorkflowRunRead, status_code=status.HTTP_202_ACCEPTED)
def start_workflow(
    company_id: UUID,
    tender_id: UUID,
    data: WorkflowStart,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> WorkflowRunRead:
    run = WorkflowRunService(session, company_id, tender_id).start(data)
    session.commit()
    session.refresh(run)
    if run.status in ("queued", "running"):
        background_tasks.add_task(
            request.app.state.workflow_runner.execute,
            run.id,
            mode="start",
        )
    return _workflow_response(session, run)


@router.get("", response_model=list[WorkflowRunRead])
def list_workflows(
    company_id: UUID,
    tender_id: UUID,
    session: Session = Depends(get_session),
) -> list[WorkflowRunRead]:
    runs = WorkflowRunService(session, company_id, tender_id).list()
    return [_workflow_response(session, run) for run in runs]


@router.get("/{workflow_id}", response_model=WorkflowRunRead)
def get_workflow(
    company_id: UUID,
    tender_id: UUID,
    workflow_id: UUID,
    session: Session = Depends(get_session),
) -> WorkflowRunRead:
    run = WorkflowRunService(session, company_id, tender_id).get(workflow_id)
    return _workflow_response(session, run)


@router.post(
    "/{workflow_id}/resume",
    response_model=WorkflowRunRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def resume_workflow(
    company_id: UUID,
    tender_id: UUID,
    workflow_id: UUID,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> WorkflowRunRead:
    service = WorkflowRunService(session, company_id, tender_id)
    run = service.request_resume(workflow_id)
    session.commit()
    session.refresh(run)
    background_tasks.add_task(
        request.app.state.workflow_runner.execute,
        run.id,
        mode="resume",
    )
    return _workflow_response(session, run)


@router.post(
    "/{workflow_id}/retry",
    response_model=WorkflowRunRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def retry_workflow(
    company_id: UUID,
    tender_id: UUID,
    workflow_id: UUID,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
    _reviewer=Depends(require_company_reviewer),
) -> WorkflowRunRead:
    service = WorkflowRunService(session, company_id, tender_id)
    run = service.request_retry(workflow_id)
    session.commit()
    session.refresh(run)
    background_tasks.add_task(
        request.app.state.workflow_runner.execute,
        run.id,
        mode="retry",
    )
    return _workflow_response(session, run)


def _workflow_response(session: Session, run: WorkflowRun) -> WorkflowRunRead:
    events = session.scalars(
        select(WorkflowEvent)
        .where(
            WorkflowEvent.company_id == run.company_id,
            WorkflowEvent.workflow_run_id == run.id,
        )
        .order_by(WorkflowEvent.created_at, WorkflowEvent.id)
    )
    return WorkflowRunRead.model_validate(
        {
            "id": run.id,
            "company_id": run.company_id,
            "tender_id": run.tender_id,
            "status": run.status,
            "current_stage": run.current_stage,
            "waiting_for": run.waiting_for,
            "waiting_document_id": run.waiting_document_id,
            "completed_stages": run.completed_stages,
            "retry_count": run.retry_count,
            "assessment_id": run.assessment_id,
            "error_code": run.error_code,
            "error_message": run.error_message,
            "created_at": run.created_at,
            "updated_at": run.updated_at,
            "completed_at": run.completed_at,
            "events": list(events),
        }
    )
