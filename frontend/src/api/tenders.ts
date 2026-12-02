import { apiRequest } from "./client";
import type { ProcessingProgress } from "./progress";

export interface Tender {
  id: string;
  company_id: string;
  title: string;
  tender_number: string | null;
  procuring_entity: string | null;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export interface AnalysisFinding {
  category: string;
  status: string;
  message: string;
}

export interface TenderAnalysis {
  id: string;
  status: string;
  findings: AnalysisFinding[];
  page_count: number | null;
  review_required: boolean;
  no_requirements_reviewed_at?: string | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface TenderDocument {
  id: string;
  company_id: string;
  tender_id: string;
  document_kind: string;
  sequence_number: number;
  original_filename: string;
  sha256: string;
  size_bytes: number;
  content_type: string;
  extraction_status: "pending" | "processing" | "completed" | "needs_ocr" | "failed";
  extraction_error: string | null;
  page_count: number | null;
  current_job_id: string | null;
  job_status: string | null;
  progress?: ProcessingProgress | null;
  latest_analysis: TenderAnalysis | null;
  created_at: string;
}

export interface TenderRequirement {
  id: string;
  tender_id: string;
  document_id: string;
  analysis_run_id: string;
  category: string;
  original_wording: string;
  reviewed_wording: string | null;
  review_status: "pending" | "approved" | "rejected";
  reviewed_at: string | null;
  source_document: string;
  source_page: number;
  extraction_method: string;
  created_at: string;
}

export type TenderRequirementDecision = "approved" | "rejected";

export interface CreateTenderRequirementCorrectionInput {
  category:
    | "eligibility"
    | "financial"
    | "technical"
    | "experience"
    | "certificate"
    | "supporting_document"
    | "deadline";
  change_type: "added" | "modified";
  wording: string;
  source_wording: string;
  source_page: number;
}

export interface TenderRequirementChange {
  id: string;
  tender_id: string;
  corrigendum_document_id: string;
  analysis_run_id: string;
  category: string;
  change_type: "added" | "modified" | "removed";
  lineage_id: string;
  baseline_requirement_id: string | null;
  baseline_change_id: string | null;
  correction_of_change_id: string | null;
  original_wording: string | null;
  original_source_document: string | null;
  original_source_page: number | null;
  amended_wording: string | null;
  reviewed_wording: string | null;
  source_wording: string;
  source_document: string;
  source_page: number;
  source_support_status: "verified" | "insufficient";
  corrigendum_sequence: number;
  review_status: "pending" | "approved" | "rejected";
  reviewed_at: string | null;
  created_at: string;
}

export interface LatestTenderRequirement {
  version_id: string;
  lineage_id: string;
  category: string;
  wording: string;
  source_document: string;
  source_page: number;
  source_support_status: "verified" | "insufficient";
  version_number: number;
  last_change_type: "added" | "modified" | null;
}

export interface CreateTenderInput {
  title: string;
  tender_number?: string;
  procuring_entity?: string;
}

function companyTendersPath(companyId: string): string {
  return `/companies/${companyId}/tenders`;
}

export function listTenders(companyId: string): Promise<Tender[]> {
  return apiRequest<Tender[]>(companyTendersPath(companyId));
}

export function createTender(
  companyId: string,
  input: CreateTenderInput,
): Promise<Tender> {
  return apiRequest<Tender>(companyTendersPath(companyId), {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function listTenderDocuments(
  companyId: string,
  tenderId: string,
): Promise<TenderDocument[]> {
  return apiRequest<TenderDocument[]>(
    `${companyTendersPath(companyId)}/${tenderId}/documents`,
  );
}

export function listCorrigenda(companyId: string, tenderId: string): Promise<TenderDocument[]> {
  return apiRequest<TenderDocument[]>(
    `${companyTendersPath(companyId)}/${tenderId}/corrigenda`,
  );
}

export function uploadCorrigendum(
  companyId: string,
  tenderId: string,
  file: File,
): Promise<TenderDocument> {
  const formData = new FormData();
  formData.append("file", file);
  return apiRequest<TenderDocument>(
    `${companyTendersPath(companyId)}/${tenderId}/corrigenda`,
    { method: "POST", body: formData },
  );
}

export function retryCorrigendumAnalysis(
  companyId: string,
  tenderId: string,
  documentId: string,
): Promise<TenderDocument> {
  return apiRequest<TenderDocument>(
    `${companyTendersPath(companyId)}/${tenderId}/corrigenda/${documentId}/retry`,
    { method: "POST" },
  );
}

export function listCorrigendumChanges(
  companyId: string,
  tenderId: string,
  documentId: string,
): Promise<TenderRequirementChange[]> {
  return apiRequest<TenderRequirementChange[]>(
    `${companyTendersPath(companyId)}/${tenderId}/corrigenda/${documentId}/changes`,
  );
}

export function editCorrigendumChange(
  companyId: string,
  tenderId: string,
  documentId: string,
  changeId: string,
  reviewedWording: string,
): Promise<TenderRequirementChange> {
  return apiRequest<TenderRequirementChange>(
    `${companyTendersPath(companyId)}/${tenderId}/corrigenda/${documentId}/changes/${changeId}`,
    {
      method: "PATCH",
      body: JSON.stringify({ reviewed_wording: reviewedWording }),
    },
  );
}

export function createCorrigendumCorrection(
  companyId: string,
  tenderId: string,
  documentId: string,
  changeId: string,
  input: CreateTenderRequirementCorrectionInput,
): Promise<TenderRequirementChange> {
  return apiRequest<TenderRequirementChange>(
    `${companyTendersPath(companyId)}/${tenderId}/corrigenda/${documentId}/changes/${changeId}/corrections`,
    {
      method: "POST",
      body: JSON.stringify(input),
    },
  );
}

export function reviewCorrigendumChange(
  companyId: string,
  tenderId: string,
  documentId: string,
  changeId: string,
  decision: TenderRequirementDecision,
): Promise<TenderRequirementChange> {
  return apiRequest<TenderRequirementChange>(
    `${companyTendersPath(companyId)}/${tenderId}/corrigenda/${documentId}/changes/${changeId}/review`,
    {
      method: "POST",
      body: JSON.stringify({ decision }),
    },
  );
}

export function listRequirementHistory(
  companyId: string,
  tenderId: string,
): Promise<TenderRequirementChange[]> {
  return apiRequest<TenderRequirementChange[]>(
    `${companyTendersPath(companyId)}/${tenderId}/requirement-history`,
  );
}

export function listLatestTenderRequirements(
  companyId: string,
  tenderId: string,
): Promise<LatestTenderRequirement[]> {
  return apiRequest<LatestTenderRequirement[]>(
    `${companyTendersPath(companyId)}/${tenderId}/latest-requirements`,
  );
}

export function listTenderRequirements(
  companyId: string,
  tenderId: string,
): Promise<TenderRequirement[]> {
  return apiRequest<TenderRequirement[]>(
    `${companyTendersPath(companyId)}/${tenderId}/requirements`,
  );
}

export function listVerifiedTenderRequirements(
  companyId: string,
  tenderId: string,
): Promise<TenderRequirement[]> {
  return apiRequest<TenderRequirement[]>(
    `${companyTendersPath(companyId)}/${tenderId}/verified-requirements`,
  );
}

export function editTenderRequirement(
  companyId: string,
  tenderId: string,
  requirementId: string,
  reviewedWording: string,
): Promise<TenderRequirement> {
  return apiRequest<TenderRequirement>(
    `${companyTendersPath(companyId)}/${tenderId}/requirements/${requirementId}`,
    {
      method: "PATCH",
      body: JSON.stringify({ reviewed_wording: reviewedWording }),
    },
  );
}

export function reviewTenderRequirement(
  companyId: string,
  tenderId: string,
  requirementId: string,
  decision: TenderRequirementDecision,
): Promise<TenderRequirement> {
  return apiRequest<TenderRequirement>(
    `${companyTendersPath(companyId)}/${tenderId}/requirements/${requirementId}/review`,
    {
      method: "POST",
      body: JSON.stringify({ decision }),
    },
  );
}

export function uploadTenderDocument(
  companyId: string,
  tenderId: string,
  file: File,
): Promise<TenderDocument> {
  const formData = new FormData();
  formData.append("file", file);
  return apiRequest<TenderDocument>(
    `${companyTendersPath(companyId)}/${tenderId}/documents`,
    { method: "POST", body: formData },
  );
}

export function retryTenderAnalysis(
  companyId: string,
  tenderId: string,
  documentId: string,
): Promise<TenderDocument> {
  return apiRequest<TenderDocument>(
    `${companyTendersPath(companyId)}/${tenderId}/documents/${documentId}/retry`,
    { method: "POST" },
  );
}

export function deleteTenderDocument(
  companyId: string,
  tenderId: string,
  documentId: string,
): Promise<void> {
  return apiRequest<void>(
    `${companyTendersPath(companyId)}/${tenderId}/documents/${documentId}`,
    { method: "DELETE" },
  );
}

export function confirmNoTenderRequirements(
  companyId: string,
  tenderId: string,
  documentId: string,
): Promise<TenderDocument> {
  return apiRequest<TenderDocument>(
    `${companyTendersPath(companyId)}/${tenderId}/documents/${documentId}/confirm-no-requirements`,
    {
      method: "POST",
      body: JSON.stringify({ confirmed: true }),
    },
  );
}
