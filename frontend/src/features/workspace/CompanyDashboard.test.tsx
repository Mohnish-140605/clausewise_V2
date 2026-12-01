import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { CompanyDocument, CompanyEvidence } from "../../api/companyEvidence";
import type {
  Tender,
  TenderDocument,
  TenderRequirement,
  TenderRequirementChange,
} from "../../api/tenders";
import type { WorkflowRun } from "../../api/workflows";
import CompanyDashboard from "./CompanyDashboard";

const companyDocument: CompanyDocument = {
  id: "company-document-1",
  company_id: "company-1",
  original_filename: "company-profile.pdf",
  sha256: "a".repeat(64),
  size_bytes: 4096,
  content_type: "application/pdf",
  extraction_status: "completed",
  extraction_error: null,
  page_count: 2,
  current_job_id: null,
  job_status: "completed",
  latest_run: null,
  created_at: "2026-01-01T00:00:00Z",
};

const approvedEvidence: CompanyEvidence = {
  id: "evidence-1",
  company_id: "company-1",
  document_id: companyDocument.id,
  run_id: "run-1",
  category: "experience",
  extracted_value: "Five years of road construction experience",
  financial_year: null,
  validity_period: null,
  source_wording: "The company has five years of road construction experience.",
  source_page: 1,
  extraction_status: "explicit",
  reviewed_value: null,
  review_status: "approved",
  reviewed_at: "2026-01-02T00:00:00Z",
  source_document: companyDocument.original_filename,
  effective_value: "Five years of road construction experience",
  created_at: "2026-01-01T00:00:00Z",
};

const pendingEvidence: CompanyEvidence = {
  ...approvedEvidence,
  id: "evidence-2",
  review_status: "pending",
  reviewed_at: null,
  effective_value: null,
};

const tender: Tender = {
  id: "tender-1",
  company_id: "company-1",
  title: "Road resurfacing",
  tender_number: "PWD-2026-01",
  procuring_entity: null,
  description: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-03T00:00:00Z",
};

const corrigendum: TenderDocument = {
  id: "corrigendum-1",
  company_id: "company-1",
  tender_id: tender.id,
  document_kind: "corrigendum",
  sequence_number: 1,
  original_filename: "amendment.pdf",
  sha256: "b".repeat(64),
  size_bytes: 1024,
  content_type: "application/pdf",
  extraction_status: "completed",
  extraction_error: null,
  page_count: 1,
  current_job_id: null,
  job_status: "completed",
  latest_analysis: null,
  created_at: "2026-01-02T00:00:00Z",
};

const requirement: TenderRequirement = {
  id: "requirement-1",
  tender_id: tender.id,
  document_id: "original-1",
  analysis_run_id: "analysis-1",
  category: "technical",
  original_wording: "Provide road construction experience.",
  reviewed_wording: null,
  review_status: "pending",
  reviewed_at: null,
  source_document: "tender.pdf",
  source_page: 2,
  extraction_method: "llm",
  created_at: "2026-01-01T00:00:00Z",
};

const change: TenderRequirementChange = {
  id: "change-1",
  tender_id: tender.id,
  corrigendum_document_id: corrigendum.id,
  analysis_run_id: "analysis-2",
  category: "technical",
  change_type: "modified",
  lineage_id: "lineage-1",
  baseline_requirement_id: requirement.id,
  baseline_change_id: null,
  correction_of_change_id: null,
  original_wording: requirement.original_wording,
  original_source_document: "tender.pdf",
  original_source_page: 2,
  amended_wording: "Provide five years of road construction experience.",
  reviewed_wording: null,
  source_wording: "Provide five years of road construction experience.",
  source_document: "amendment.pdf",
  source_page: 1,
  source_support_status: "verified",
  corrigendum_sequence: 1,
  review_status: "pending",
  reviewed_at: null,
  created_at: "2026-01-02T00:00:00Z",
};

const workflow: WorkflowRun = {
  id: "workflow-1",
  company_id: "company-1",
  tender_id: tender.id,
  status: "completed",
  current_stage: "completed",
  waiting_for: null,
  waiting_document_id: null,
  completed_stages: ["completed"],
  retry_count: 0,
  assessment_id: null,
  error_code: null,
  error_message: null,
  created_at: "2026-01-03T00:00:00Z",
  updated_at: "2026-01-03T00:00:00Z",
  completed_at: "2026-01-03T00:00:00Z",
  events: [
    {
      id: "event-1",
      event_type: "workflow_completed",
      stage: "completed",
      details: {},
      created_at: "2026-01-03T00:00:00Z",
    },
  ],
};

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

describe("company dashboard", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/companies/company-1/documents")) {
          return Promise.resolve(jsonResponse([]));
        }
        if (url.endsWith("/companies/company-1/evidence")) {
          return Promise.resolve(jsonResponse([]));
        }
        if (url.endsWith("/companies/company-1/tenders")) {
          return Promise.resolve(jsonResponse([]));
        }
        return Promise.resolve(jsonResponse([]));
      }),
    );
  });

  it("shows genuine zero counts, an empty-state upload action, and navigation", async () => {
    const onNavigate = vi.fn();
    render(
      <CompanyDashboard
        companyId="company-1"
        company={{ name: "Northstar Works", industry: "Engineering" }}
        onNavigate={onNavigate}
      />,
    );

    expect(await screen.findByText("Northstar Works")).toBeInTheDocument();
    expect(screen.getByText("Engineering")).toBeInTheDocument();
    expect(screen.getByText("Start with company evidence")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Upload Company Documents" }));
    expect(onNavigate).toHaveBeenCalledWith("evidence");
    expect(screen.getByText("No workflow activity or tenders have been recorded for this company yet."))
      .toBeInTheDocument();
  });

  it("prompts tender analysis when approved evidence exists without tenders", async () => {
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/companies/company-1/documents")) {
        return Promise.resolve(jsonResponse([companyDocument]));
      }
      if (url.endsWith("/companies/company-1/evidence")) {
        return Promise.resolve(jsonResponse([approvedEvidence]));
      }
      return Promise.resolve(jsonResponse([]));
    });
    const onNavigate = vi.fn();

    render(
      <CompanyDashboard
        companyId="company-1"
        company={{ name: "Northstar Works", industry: "Engineering" }}
        onNavigate={onNavigate}
      />,
    );

    expect(await screen.findByText("Company evidence is ready")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Analyse a New Tender" }));
    expect(onNavigate).toHaveBeenCalledWith("tenders");
  });

  it("aggregates persisted evidence, tender, corrigendum and workflow data", async () => {
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/companies/company-1/documents")) {
        return Promise.resolve(jsonResponse([companyDocument]));
      }
      if (url.endsWith("/companies/company-1/evidence")) {
        return Promise.resolve(jsonResponse([approvedEvidence, pendingEvidence]));
      }
      if (url.endsWith("/companies/company-1/tenders")) {
        return Promise.resolve(jsonResponse([tender]));
      }
      if (url.endsWith("/tender-1/requirements")) {
        return Promise.resolve(jsonResponse([requirement]));
      }
      if (url.endsWith("/tender-1/corrigenda")) {
        return Promise.resolve(jsonResponse([corrigendum]));
      }
      if (url.endsWith("/tender-1/workflows")) {
        return Promise.resolve(jsonResponse([workflow]));
      }
      if (url.endsWith("/corrigenda/corrigendum-1/changes")) {
        return Promise.resolve(jsonResponse([change]));
      }
      return Promise.resolve(jsonResponse([]));
    });

    render(
      <CompanyDashboard
        companyId="company-1"
        company={{ name: "Northstar Works", industry: "Engineering" }}
        onNavigate={vi.fn()}
      />,
    );

    expect(await screen.findByText("Workflow completed.")).toBeInTheDocument();
    expect(screen.getByText("Analyse a New Tender")).toBeInTheDocument();

    expectMetric("Uploaded company documents", "1");
    expectMetric("Approved company evidence", "1");
    expectMetric("Pending evidence reviews", "1");
    expectMetric("Company tenders", "1");
    expectMetric("Pending requirement reviews", "2");
    expectMetric("Corrigenda analysed", "1");
  });
});

function expectMetric(label: string, value: string) {
  const metric = screen.getByText(label).closest(".dashboard-metric");
  expect(metric).not.toBeNull();
  expect(within(metric as HTMLElement).getByText(value)).toBeInTheDocument();
}
