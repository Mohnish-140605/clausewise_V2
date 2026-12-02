import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Tender } from "../../api/tenders";
import type { WorkflowRun } from "../../api/workflows";
import AgentMonitoringPage from "./AgentMonitoringPage";

const tender: Tender = {
  id: "tender-1",
  company_id: "company-1",
  title: "Road resurfacing",
  tender_number: "PWD-2026-01",
  procuring_entity: null,
  description: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

function workflow(overrides: Partial<WorkflowRun> = {}): WorkflowRun {
  return {
    id: "workflow-1",
    company_id: "company-1",
    tender_id: tender.id,
    status: "running",
    current_stage: "original_analysis",
    waiting_for: null,
    waiting_document_id: null,
    completed_stages: [],
    retry_count: 0,
    assessment_id: null,
    error_code: null,
    error_message: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:01Z",
    completed_at: null,
    events: [
      {
        id: "event-1",
        event_type: "stage_started",
        stage: "original_analysis",
        details: {},
        created_at: "2026-01-01T00:00:01Z",
      },
    ],
    ...overrides,
  };
}

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

function mockMonitoringApi(workflows: WorkflowRun[]) {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/companies/company-1/tenders")) {
        return Promise.resolve(jsonResponse([tender]));
      }
      if (url.endsWith("/tender-1/workflows")) {
        return Promise.resolve(jsonResponse(workflows));
      }
      if (url.endsWith("/companies/company-1/documents")) {
        return Promise.resolve(jsonResponse([]));
      }
      return Promise.resolve(jsonResponse([]));
    }),
  );
}

describe("agent and workflow monitoring", () => {
  beforeEach(() => {
    mockMonitoringApi([]);
  });

  it("shows agent responsibility, recorded running status, related events and module link", async () => {
    mockMonitoringApi([workflow()]);
    const onNavigate = vi.fn();

    render(
      <AgentMonitoringPage
        companyId="company-1"
        page="tender-analysis"
        onNavigate={onNavigate}
      />,
    );

    expect(await screen.findByRole("heading", { name: "Tender Analysis Agent" }))
      .toBeInTheDocument();
    expect(screen.getByText("Original tender PDF documents")).toBeInTheDocument();
    expect(screen.getByText("Road resurfacing")).toBeInTheDocument();
    expect(screen.getByText("In progress")).toBeInTheDocument();
    expect(screen.getByText("Stage started: Analyzing original tender."))
      .toBeInTheDocument();
    expect(screen.getByText(
      (_, element) =>
        element?.tagName === "SPAN" &&
        element.textContent?.includes("Responsible: Tender Analysis Agent") === true,
    )).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Open Company Tenders" }));
    expect(onNavigate).toHaveBeenCalledWith("tenders");
  });

  it("reports evidence document processing data without asserting an agent execution", async () => {
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/companies/company-1/tenders")) {
        return Promise.resolve(jsonResponse([]));
      }
      if (url.endsWith("/companies/company-1/documents")) {
        return Promise.resolve(jsonResponse([
          {
            id: "doc-1",
            company_id: "company-1",
            original_filename: "profile.pdf",
            sha256: "a".repeat(64),
            size_bytes: 100,
            content_type: "application/pdf",
            extraction_status: "processing",
            extraction_error: null,
            page_count: 1,
            current_job_id: "job-1",
            job_status: "processing",
            latest_run: null,
            created_at: "2026-01-01T00:00:00Z",
          },
        ]));
      }
      return Promise.resolve(jsonResponse([]));
    });

    render(
      <AgentMonitoringPage
        companyId="company-1"
        page="company-evidence"
        onNavigate={vi.fn()}
      />,
    );

    expect(await screen.findByText(/not an agent execution claim/i)).toBeInTheDocument();
    expect(screen.getByText("Processing")).toBeInTheDocument();
    expect(screen.getByText("No related workflow events have been recorded."))
      .toBeInTheDocument();
  });

  it("shows human-review waits and failures from workflow records without relabeling them as agent runs", async () => {
    const waitingWorkflow = workflow({
      id: "workflow-waiting",
      status: "waiting_for_review",
      current_stage: "requirement_review",
      waiting_for: "requirement_review",
      updated_at: "2026-01-01T00:00:02Z",
      events: [
        {
          id: "event-waiting",
          event_type: "workflow_paused",
          stage: "requirement_review",
          details: {},
          created_at: "2026-01-01T00:00:02Z",
        },
      ],
    });
    const failedWorkflow = workflow({
      id: "workflow-failed",
      status: "failed",
      current_stage: "corrigendum_1_analysis",
      error_message: "Corrigendum processing failed.",
      updated_at: "2026-01-01T00:00:03Z",
      events: [
        {
          id: "event-failed",
          event_type: "workflow_failed",
          stage: "corrigendum_1_analysis",
          details: { error_code: "analysis_failed" },
          created_at: "2026-01-01T00:00:03Z",
        },
      ],
    });
    const completedWorkflow = workflow({
      id: "workflow-completed",
      status: "completed",
      current_stage: "compliance_assessment",
      updated_at: "2026-01-01T00:00:04Z",
      completed_at: "2026-01-01T00:00:04Z",
      events: [
        {
          id: "event-completed",
          event_type: "workflow_completed",
          stage: "compliance_assessment",
          details: {},
          created_at: "2026-01-01T00:00:04Z",
        },
      ],
    });
    mockMonitoringApi([waitingWorkflow, failedWorkflow, completedWorkflow]);

    render(
      <AgentMonitoringPage
        companyId="company-1"
        page="workflow-activity"
        onNavigate={vi.fn()}
      />,
    );

    expect(await screen.findByText("Human review required: requirement review"))
      .toBeInTheDocument();
    expect(screen.getByText("Responsible: Human review")).toBeInTheDocument();
    expect(screen.getByText("Waiting for human review")).toBeInTheDocument();
    expect(screen.getAllByText("Failed")).toHaveLength(2);
    expect(screen.getByText(
      (_, element) =>
        element?.tagName === "SPAN" &&
        element.textContent?.trim() === "Responsible: Corrigendum Analysis Agent",
    )).toBeInTheDocument();
    expect(screen.getByText("Corrigendum processing failed.")).toBeInTheDocument();

    const events = screen.getByRole("list", { name: "Recorded workflow events" });
    expect(within(events).getByText("Workflow paused while waiting for requirement review."))
      .toBeInTheDocument();
    expect(within(events).getByText("Workflow failed: analysis_failed."))
      .toBeInTheDocument();
    expect(within(events).getByText("Workflow completed.")).toBeInTheDocument();
    expect(within(events).getByText("Pending")).toBeInTheDocument();
    expect(within(events).getByText("Successful")).toBeInTheDocument();
    const eventDescriptions = within(events)
      .getAllByRole("listitem")
      .map((item) => item.textContent ?? "");
    expect(eventDescriptions[0]).toContain("Workflow paused");
    expect(eventDescriptions[1]).toContain("Workflow failed");
    expect(eventDescriptions[2]).toContain("Workflow completed");
  });

  it("links the compliance component to the existing compliance assessment workspace", async () => {
    mockMonitoringApi([]);

    render(
      <AgentMonitoringPage
        companyId="company-1"
        page="compliance"
        onNavigate={vi.fn()}
      />,
    );

    expect(await screen.findByRole("heading", { name: "Compliance Assessment Engine" }))
      .toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Tender Compliance Assessment" }))
      .toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Tender" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open Compliance Assessment" })).toBeInTheDocument();
  });
});
