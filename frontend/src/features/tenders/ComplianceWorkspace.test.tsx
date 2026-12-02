import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type {
  ComplianceAssessment,
  ComplianceAssessmentSummary,
} from "../../api/compliance";
import type { CompanyDocument } from "../../api/companyEvidence";
import type { TenderDocument } from "../../api/tenders";
import type { WorkflowEvent, WorkflowRun } from "../../api/workflows";
import ComplianceWorkspace from "./ComplianceWorkspace";

const evidence = {
  evidence_id: "evidence-1",
  category: "financial",
  value: "Annual turnover INR 75 lakh",
  financial_year: "2024-25",
  validity_period: null,
  source_wording: "The company achieved annual turnover of INR 75 lakh.",
  source_document: "company-financials.pdf",
  source_page: 1,
  extraction_status: "explicit" as const,
};

const result = {
  id: "result-1",
  ordinal: 0,
  requirement_version_id: "version-1",
  requirement_version_kind: "change" as const,
  requirement_lineage_id: "lineage-1",
  category: "financial",
  requirement_wording: "Minimum annual turnover shall be INR 1 crore.",
  requirement_source_document: "corrigendum.pdf",
  requirement_source_page: 1,
  requirement_source_wording: "Minimum annual turnover shall be INR 1 crore.",
  source_support_status: "verified" as const,
  outcome: "non_compliant" as const,
  comparison: "Annual turnover INR 75 lakh is below INR 1 crore.",
  explanation: "The approved turnover is below the latest tender minimum.",
  evidence_considered: [evidence],
};

const assessment: ComplianceAssessment = {
  id: "assessment-1",
  company_id: "company-1",
  tender_id: "tender-1",
  outcome: "non_compliant",
  result_count: 1,
  created_at: "2026-01-01T00:00:00Z",
  results: [result],
};

const summary: ComplianceAssessmentSummary = {
  id: assessment.id,
  company_id: assessment.company_id,
  tender_id: assessment.tender_id,
  outcome: assessment.outcome,
  result_count: assessment.result_count,
  created_at: assessment.created_at,
};

const companyDocument: CompanyDocument = {
  id: "company-document-1",
  company_id: "company-1",
  original_filename: "company-financials.pdf",
  sha256: "a".repeat(64),
  size_bytes: 100,
  content_type: "application/pdf",
  extraction_status: "completed",
  extraction_error: null,
  page_count: 1,
  current_job_id: null,
  job_status: "completed",
  latest_run: null,
  created_at: "2026-01-01T00:00:00Z",
};

const originalTenderDocument: TenderDocument = {
  id: "tender-document-1",
  company_id: "company-1",
  tender_id: "tender-1",
  document_kind: "original",
  sequence_number: 0,
  original_filename: "original-tender.pdf",
  sha256: "b".repeat(64),
  size_bytes: 100,
  content_type: "application/pdf",
  extraction_status: "completed",
  extraction_error: null,
  page_count: 1,
  current_job_id: null,
  job_status: "completed",
  latest_analysis: null,
  created_at: "2026-01-01T00:00:00Z",
};

const workflow: WorkflowRun = {
  id: "workflow-1",
  company_id: "company-1",
  tender_id: "tender-1",
  status: "waiting_for_review",
  current_stage: "original_review",
  waiting_for: "requirement_review",
  waiting_document_id: "tender-document-1",
  completed_stages: ["validate", "original_analysis"],
  retry_count: 0,
  assessment_id: null,
  error_code: null,
  error_message: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
  completed_at: null,
  events: [],
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("compliance workspace", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? "GET";
        if (url.endsWith("/assessments") && method === "GET") {
          return Promise.resolve(jsonResponse([]));
        }
        if (url.endsWith("/assessments") && method === "POST") {
          return Promise.resolve(jsonResponse(assessment, 201));
        }
        if (url.endsWith("/assessments/assessment-1")) {
          return Promise.resolve(jsonResponse(assessment));
        }
        return Promise.resolve(jsonResponse([]));
      }),
    );
  });

  it("runs an assessment and shows requirement, evidence, outcome and citations", async () => {
    render(<ComplianceWorkspace companyId="company-1" tenderId="tender-1" />);

    const runButton = await screen.findByRole("button", { name: /Run Assessment/i });
    await waitFor(() => expect(runButton).toBeEnabled());
    fireEvent.click(runButton);

    expect(await screen.findByText("Overall Result")).toBeInTheDocument();
    expect(screen.getAllByText("Non-Compliant").length).toBeGreaterThan(0);
    expect(
      screen.getAllByText("Minimum annual turnover shall be INR 1 crore."),
    ).toHaveLength(2);
    expect(screen.getByText(/corrigendum\.pdf · Page 1/)).toBeInTheDocument();
    expect(screen.getByText("Annual turnover INR 75 lakh")).toBeInTheDocument();
    expect(screen.getByText(/company-financials\.pdf · Page 1 · 2024-25/)).toBeInTheDocument();
    expect(screen.getByText(/approved turnover is below the latest tender minimum/)).toBeInTheDocument();
  });

  it("loads saved assessment history and detail after a page refresh", async () => {
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/assessments")) return Promise.resolve(jsonResponse([summary]));
      if (url.endsWith("/assessments/assessment-1")) {
        return Promise.resolve(jsonResponse(assessment));
      }
      return Promise.resolve(jsonResponse([]));
    });

    render(<ComplianceWorkspace companyId="company-1" tenderId="tender-1" />);

    fireEvent.click(
      await screen.findByRole("button", { name: /Non-Compliant.*1 requirements/ }),
    );
    expect(await screen.findByText("Overall Result")).toBeInTheDocument();
    expect(screen.getAllByText("Non-Compliant").length).toBeGreaterThan(0);
  });

  it("prominently flags an approved requirement whose citation is unsupported", async () => {
    const unsupported = {
      ...assessment,
      results: [
        {
          ...result,
          source_support_status: "insufficient" as const,
          evidence_considered: [],
        },
      ],
    };
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/assessments") && (init?.method ?? "GET") === "GET") {
        return Promise.resolve(jsonResponse([]));
      }
      if (url.endsWith("/assessments") && init?.method === "POST") {
        return Promise.resolve(jsonResponse(unsupported, 201));
      }
      return Promise.resolve(jsonResponse([]));
    });

    render(<ComplianceWorkspace companyId="company-1" tenderId="tender-1" />);
    const runButton = await screen.findByRole("button", { name: /Run Assessment/i });
    await waitFor(() => expect(runButton).toBeEnabled());
    fireEvent.click(runButton);

    expect(
      await screen.findByText(/not fully supported by its cited source/),
    ).toBeInTheDocument();
    expect(screen.getByText("No company evidence was used.")).toBeInTheDocument();
  });

  it("starts the coordinated workflow with selected company documents and shows its review checkpoint", async () => {
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/assessments")) return Promise.resolve(jsonResponse([]));
      if (url.endsWith("/companies/company-1/documents")) {
        return Promise.resolve(jsonResponse([companyDocument]));
      }
      if (url.endsWith("/tender-1/documents")) {
        return Promise.resolve(jsonResponse([originalTenderDocument]));
      }
      if (url.endsWith("/workflows") && init?.method === "POST") {
        return Promise.resolve(jsonResponse(workflow, 202));
      }
      if (url.endsWith("/workflows")) return Promise.resolve(jsonResponse([]));
      return Promise.resolve(jsonResponse([]));
    });

    render(<ComplianceWorkspace companyId="company-1" tenderId="tender-1" />);
    const startButton = await screen.findByRole("button", {
      name: /Start Workflow/i,
    });
    expect(await screen.findByText("company-financials.pdf")).toBeInTheDocument();
    fireEvent.click(startButton);

    expect(await screen.findByText("Workflow Waiting for human review")).toBeInTheDocument();
    expect(
      screen.getByText(/Review and approve or reject extracted tender requirements/),
    ).toBeInTheDocument();
    const request = vi
      .mocked(fetch)
      .mock.calls.find(([url, init]) => String(url).endsWith("/workflows") && init?.method === "POST");
    expect(request).toBeDefined();
    const body = JSON.parse(String(request?.[1]?.body)) as {
      company_document_ids: string[];
      idempotency_key: string;
    };
    expect(body.company_document_ids).toEqual(["company-document-1"]);
    expect(body.idempotency_key).toBeTruthy();
  });

  it("blocks workflow start when the original tender is missing and opens that tender for upload", async () => {
    const onNavigateToTenderUpload = vi.fn();

    render(
      <ComplianceWorkspace
        companyId="company-1"
        tenderId="tender-1"
        onNavigateToTenderUpload={onNavigateToTenderUpload}
      />,
    );

    const startButton = await screen.findByRole("button", {
      name: /Start Workflow/i,
    });
    expect(await screen.findByText("Upload an original tender PDF before starting this workflow."))
      .toBeInTheDocument();
    expect(startButton).toBeDisabled();

    fireEvent.click(
      screen.getByRole("button", { name: "Open this tender to upload its original PDF" }),
    );
    expect(onNavigateToTenderUpload).toHaveBeenCalledOnce();
    expect(
      vi.mocked(fetch).mock.calls.some(
        ([url, init]) => String(url).endsWith("/workflows") && init?.method === "POST",
      ),
    ).toBe(false);
  });

  it("shows chronological workflow events with meaningful descriptions and outcomes", async () => {
    const events: WorkflowEvent[] = [
      {
        id: "event-9",
        event_type: "workflow_completed",
        stage: "completed",
        details: {},
        created_at: "2026-02-09T10:00:00Z",
      },
      {
        id: "event-8",
        event_type: "workflow_failed",
        stage: "compliance_assessment",
        details: { error_code: "assessment_failed" },
        created_at: "2026-02-07T10:00:00Z",
      },
      {
        id: "event-7",
        event_type: "workflow_retry_requested",
        stage: "compliance_assessment",
        details: { retry_count: 1 },
        created_at: "2026-02-08T10:00:00Z",
      },
      {
        id: "event-6",
        event_type: "workflow_resume_requested",
        stage: "corrigendum_review",
        details: { source: "human_review", decision: "rejected" },
        created_at: "2026-02-06T10:00:00Z",
      },
      {
        id: "event-5",
        event_type: "workflow_resume_requested",
        stage: "requirement_review",
        details: { source: "human_review", decision: "approved" },
        created_at: "2026-02-05T10:00:00Z",
      },
      {
        id: "event-4",
        event_type: "workflow_paused",
        stage: "requirement_review",
        details: {},
        created_at: "2026-02-04T10:00:00Z",
      },
      {
        id: "event-3",
        event_type: "stage_completed",
        stage: "original_analysis",
        details: {},
        created_at: "2026-02-03T10:00:00Z",
      },
      {
        id: "event-2",
        event_type: "stage_started",
        stage: "original_analysis",
        details: {},
        created_at: "2026-02-02T10:00:00Z",
      },
      {
        id: "event-1",
        event_type: "workflow_created",
        stage: "validate",
        details: {},
        created_at: "2026-02-01T10:00:00Z",
      },
    ];
    const completedWorkflow = { ...workflow, status: "completed" as const, events };
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/assessments")) return Promise.resolve(jsonResponse([]));
      if (url.endsWith("/documents")) return Promise.resolve(jsonResponse([]));
      if (url.endsWith("/workflows")) return Promise.resolve(jsonResponse([completedWorkflow]));
      return Promise.resolve(jsonResponse([]));
    });

    render(<ComplianceWorkspace companyId="company-1" tenderId="tender-1" />);

    const history = await screen.findByRole("list", { name: "Workflow event history" });
    const items = within(history).getAllByRole("listitem");
    expect(items.map((item) => item.querySelector("strong")?.textContent)).toEqual([
      "Workflow started.",
      "Stage started: Analyzing original tender.",
      "Stage completed: Analyzing original tender.",
      "Workflow paused while waiting for requirement review.",
      "Tender requirement approved.",
      "Corrigendum change rejected.",
      "Workflow failed: assessment_failed.",
      "Workflow retry requested (attempt 1).",
      "Workflow completed.",
    ]);
    expect(within(items[0]).getByText("Pending")).toBeInTheDocument();
    expect(within(items[2]).getByText("Successful")).toBeInTheDocument();
    expect(within(items[3]).getByText("Pending")).toBeInTheDocument();
    expect(within(items[5]).getByText("Failed")).toBeInTheDocument();
    expect(within(items[6]).getByText("Failed")).toBeInTheDocument();
    expect(within(items[7]).getByText("Pending")).toBeInTheDocument();
    expect(within(items[8]).getByText("Successful")).toBeInTheDocument();
    expect(
      within(items[0]).getByText(new Date(events[8].created_at).toLocaleString()),
    ).toBeInTheDocument();
  });

  it("shows an empty state when the workflow has no events", async () => {
    const completedWorkflow = { ...workflow, status: "completed" as const };
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/assessments")) return Promise.resolve(jsonResponse([]));
      if (url.endsWith("/documents")) return Promise.resolve(jsonResponse([]));
      if (url.endsWith("/workflows")) return Promise.resolve(jsonResponse([completedWorkflow]));
      return Promise.resolve(jsonResponse([]));
    });

    render(<ComplianceWorkspace companyId="company-1" tenderId="tender-1" />);

    expect(
      await screen.findByText("No workflow events have been recorded yet."),
    ).toBeInTheDocument();
  });

  it("refreshes event history when workflow polling returns updated events", async () => {
    const startedEvent: WorkflowEvent = {
      id: "event-started",
      event_type: "workflow_created",
      stage: "validate",
      details: {},
      created_at: "2026-03-01T10:00:00Z",
    };
    const stageEvent: WorkflowEvent = {
      id: "event-stage",
      event_type: "stage_started",
      stage: "original_analysis",
      details: {},
      created_at: "2026-03-01T10:01:00Z",
    };
    let detailRequests = 0;
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/assessments")) return Promise.resolve(jsonResponse([]));
      if (url.endsWith("/documents")) return Promise.resolve(jsonResponse([]));
      if (url.endsWith("/workflows/workflow-1")) {
        detailRequests += 1;
        return Promise.resolve(
          jsonResponse({ ...workflow, events: [startedEvent, stageEvent] }),
        );
      }
      if (url.endsWith("/workflows")) {
        return Promise.resolve(jsonResponse([{ ...workflow, events: [startedEvent] }]));
      }
      return Promise.resolve(jsonResponse([]));
    });

    render(<ComplianceWorkspace companyId="company-1" tenderId="tender-1" />);

    await waitFor(
      () => {
        expect(screen.getByText("Stage started: Analyzing original tender.")).toBeInTheDocument();
        expect(detailRequests).toBeGreaterThan(0);
      },
      { timeout: 3500 },
    );
  });
});
