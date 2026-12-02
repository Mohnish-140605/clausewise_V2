import { apiRequest } from "./client";
import type { ProcessingProgress } from "./progress";

export type CompanyDocumentStatus =
  | "pending"
  | "processing"
  | "completed"
  | "needs_ocr"
  | "failed";

export interface CompanyEvidenceRun {
  id: string;
  status: "processing" | "completed" | "needs_ocr" | "failed";
  evidence_count: number;
  page_count: number | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface CompanyDocument {
  id: string;
  company_id: string;
  original_filename: string;
  sha256: string;
  size_bytes: number;
  content_type: string;
  extraction_status: CompanyDocumentStatus;
  extraction_error: string | null;
  page_count: number | null;
  current_job_id: string | null;
  job_status: string | null;
  progress?: ProcessingProgress | null;
  latest_run: CompanyEvidenceRun | null;
  created_at: string;
}

export type CompanyEvidenceCategory =
  | "eligibility"
  | "financial"
  | "experience"
  | "technical"
  | "certificate"
  | "supporting_document"
  | "business_information";

export type EvidenceReviewStatus = "pending" | "approved" | "rejected";

export interface CompanyEvidence {
  id: string;
  company_id: string;
  document_id: string;
  run_id: string;
  category: CompanyEvidenceCategory;
  extracted_value: string;
  financial_year: string | null;
  validity_period: string | null;
  source_wording: string;
  source_page: number;
  extraction_status: "explicit" | "uncertain";
  reviewed_value: string | null;
  review_status: EvidenceReviewStatus;
  reviewed_at: string | null;
  source_document: string;
  effective_value: string | null;
  created_at: string;
}

function companyDocumentsPath(companyId: string): string {
  return `/companies/${companyId}/documents`;
}

export function listCompanyDocuments(companyId: string): Promise<CompanyDocument[]> {
  return apiRequest<CompanyDocument[]>(companyDocumentsPath(companyId));
}

export function uploadCompanyDocument(
  companyId: string,
  file: File,
): Promise<CompanyDocument> {
  const formData = new FormData();
  formData.append("file", file);
  return apiRequest<CompanyDocument>(companyDocumentsPath(companyId), {
    method: "POST",
    body: formData,
  });
}

export function companyDocumentFilePath(companyId: string, documentId: string): string {
  return `${companyDocumentsPath(companyId)}/${documentId}/file`;
}

export function retryCompanyDocument(
  companyId: string,
  documentId: string,
): Promise<CompanyDocument> {
  return apiRequest<CompanyDocument>(
    `${companyDocumentsPath(companyId)}/${documentId}/retry`,
    { method: "POST" },
  );
}

export function deleteCompanyDocument(
  companyId: string,
  documentId: string,
): Promise<void> {
  return apiRequest<void>(
    `${companyDocumentsPath(companyId)}/${documentId}`,
    { method: "DELETE" },
  );
}

export function listCompanyEvidence(
  companyId: string,
  reviewStatus?: EvidenceReviewStatus,
): Promise<CompanyEvidence[]> {
  const query = reviewStatus ? `?review_status=${reviewStatus}` : "";
  return apiRequest<CompanyEvidence[]>(`/companies/${companyId}/evidence${query}`);
}

export function listVerifiedCompanyEvidence(companyId: string): Promise<CompanyEvidence[]> {
  return apiRequest<CompanyEvidence[]>(`/companies/${companyId}/verified-evidence`);
}

export function editCompanyEvidence(
  companyId: string,
  evidenceId: string,
  reviewedValue: string,
): Promise<CompanyEvidence> {
  return apiRequest<CompanyEvidence>(
    `/companies/${companyId}/evidence/${evidenceId}`,
    {
      method: "PATCH",
      body: JSON.stringify({ reviewed_value: reviewedValue }),
    },
  );
}

export function reviewCompanyEvidence(
  companyId: string,
  evidenceId: string,
  decision: Exclude<EvidenceReviewStatus, "pending">,
): Promise<CompanyEvidence> {
  return apiRequest<CompanyEvidence>(
    `/companies/${companyId}/evidence/${evidenceId}/review`,
    {
      method: "POST",
      body: JSON.stringify({ decision }),
    },
  );
}
