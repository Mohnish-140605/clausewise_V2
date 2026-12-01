import { apiRequest } from "./client";

export type WorkflowStatus =
  | "queued"
  | "running"
  | "waiting_for_review"
  | "waiting_for_job"
  | "failed"
  | "completed";

export interface WorkflowEvent {
  id: string;
  event_type: string;
  stage: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface WorkflowRun {
  id: string;
  company_id: string;
  tender_id: string;
  status: WorkflowStatus;
  current_stage: string;
  waiting_for: string | null;
  waiting_document_id: string | null;
  completed_stages: string[];
  retry_count: number;
  assessment_id: string | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  events: WorkflowEvent[];
}

interface WorkflowStartRequest {
  idempotency_key: string;
  company_document_ids: string[];
}

function workflowsPath(companyId: string, tenderId: string): string {
  return `/companies/${companyId}/tenders/${tenderId}/workflows`;
}

export function listWorkflows(companyId: string, tenderId: string): Promise<WorkflowRun[]> {
  return apiRequest<WorkflowRun[]>(workflowsPath(companyId, tenderId));
}

export function startWorkflow(
  companyId: string,
  tenderId: string,
  body: WorkflowStartRequest,
): Promise<WorkflowRun> {
  return apiRequest<WorkflowRun>(workflowsPath(companyId, tenderId), {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function resumeWorkflow(
  companyId: string,
  tenderId: string,
  workflowId: string,
): Promise<WorkflowRun> {
  return apiRequest<WorkflowRun>(`${workflowsPath(companyId, tenderId)}/${workflowId}/resume`, {
    method: "POST",
  });
}

export function retryWorkflow(
  companyId: string,
  tenderId: string,
  workflowId: string,
): Promise<WorkflowRun> {
  return apiRequest<WorkflowRun>(`${workflowsPath(companyId, tenderId)}/${workflowId}/retry`, {
    method: "POST",
  });
}

export function getWorkflow(
  companyId: string,
  tenderId: string,
  workflowId: string,
): Promise<WorkflowRun> {
  return apiRequest<WorkflowRun>(`${workflowsPath(companyId, tenderId)}/${workflowId}`);
}
