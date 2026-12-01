import { apiRequest } from "./client";

export type ComplianceOutcome =
  | "compliant"
  | "partially_compliant"
  | "non_compliant"
  | "insufficient_evidence"
  | "requires_review";

export interface ComplianceEvidence {
  evidence_id: string;
  category: string;
  value: string;
  financial_year: string | null;
  validity_period: string | null;
  source_wording: string;
  source_document: string;
  source_page: number;
  extraction_status: "explicit" | "uncertain";
}

export interface ComplianceAssessmentItem {
  id: string;
  ordinal: number;
  requirement_version_id: string;
  requirement_version_kind: "requirement" | "change";
  requirement_lineage_id: string;
  category: string;
  requirement_wording: string;
  requirement_source_document: string;
  requirement_source_page: number;
  requirement_source_wording: string;
  source_support_status: "verified" | "insufficient";
  outcome: ComplianceOutcome;
  comparison: string;
  explanation: string;
  evidence_considered: ComplianceEvidence[];
}

export interface ComplianceAssessmentSummary {
  id: string;
  company_id: string;
  tender_id: string;
  outcome: ComplianceOutcome;
  result_count: number;
  created_at: string;
}

export interface ComplianceAssessment extends ComplianceAssessmentSummary {
  results: ComplianceAssessmentItem[];
}

function assessmentsPath(companyId: string, tenderId: string): string {
  return `/companies/${companyId}/tenders/${tenderId}/assessments`;
}

export function listComplianceAssessments(
  companyId: string,
  tenderId: string,
): Promise<ComplianceAssessmentSummary[]> {
  return apiRequest<ComplianceAssessmentSummary[]>(
    assessmentsPath(companyId, tenderId),
  );
}

export function createComplianceAssessment(
  companyId: string,
  tenderId: string,
): Promise<ComplianceAssessment> {
  return apiRequest<ComplianceAssessment>(
    assessmentsPath(companyId, tenderId),
    { method: "POST" },
  );
}

export function getComplianceAssessment(
  companyId: string,
  tenderId: string,
  assessmentId: string,
): Promise<ComplianceAssessment> {
  return apiRequest<ComplianceAssessment>(
    `${assessmentsPath(companyId, tenderId)}/${assessmentId}`,
  );
}
