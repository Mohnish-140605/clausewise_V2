import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type {
  LatestTenderRequirement,
  Tender,
  TenderDocument,
  TenderRequirement,
} from "../../api/tenders";
import CorrigendumAnalysisWorkspace from "./CorrigendumAnalysisWorkspace";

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

const originalDocument: TenderDocument = {
  id: "original-1",
  company_id: "company-1",
  tender_id: tender.id,
  document_kind: "original",
  sequence_number: 1,
  original_filename: "original-tender.pdf",
  sha256: "a".repeat(64),
  size_bytes: 4096,
  content_type: "application/pdf",
  extraction_status: "completed",
  extraction_error: null,
  page_count: 2,
  current_job_id: null,
  job_status: "completed",
  latest_analysis: null,
  created_at: "2026-01-01T00:00:00Z",
};

const approvedRequirement: TenderRequirement = {
  id: "requirement-1",
  tender_id: tender.id,
  document_id: originalDocument.id,
  analysis_run_id: "analysis-1",
  category: "technical",
  original_wording: "Provide road construction experience.",
  reviewed_wording: null,
  review_status: "approved",
  reviewed_at: "2026-01-01T00:00:00Z",
  source_document: originalDocument.original_filename,
  source_page: 2,
  extraction_method: "llm",
  created_at: "2026-01-01T00:00:00Z",
};

const latestRequirement: LatestTenderRequirement = {
  version_id: approvedRequirement.id,
  lineage_id: "lineage-1",
  category: approvedRequirement.category,
  wording: approvedRequirement.original_wording,
  source_document: approvedRequirement.source_document,
  source_page: approvedRequirement.source_page,
  source_support_status: "verified",
  version_number: 1,
  last_change_type: null,
};

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

describe("corrigendum analysis section", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/companies/company-1/tenders")) {
          return Promise.resolve(jsonResponse([]));
        }
        return Promise.resolve(jsonResponse([]));
      }),
    );
  });

  it("requires an existing tender and offers navigation to create one", async () => {
    const onNavigateToTenders = vi.fn();
    render(
      <CorrigendumAnalysisWorkspace
        companyId="company-1"
        onNavigateToTenders={onNavigateToTenders}
      />,
    );

    expect(await screen.findByText("No tender available")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Go to Company Tenders" }));
    expect(onNavigateToTenders).toHaveBeenCalledOnce();
  });

  it("reuses the existing corrigendum upload and compliance workspaces for a selected tender", async () => {
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/companies/company-1/tenders")) {
        return Promise.resolve(jsonResponse([tender]));
      }
      if (url.endsWith("/tender-1/documents")) {
        return Promise.resolve(jsonResponse([originalDocument]));
      }
      if (url.endsWith("/tender-1/requirements")) {
        return Promise.resolve(jsonResponse([approvedRequirement]));
      }
      if (url.endsWith("/tender-1/latest-requirements")) {
        return Promise.resolve(jsonResponse([latestRequirement]));
      }
      return Promise.resolve(jsonResponse([]));
    });

    render(
      <CorrigendumAnalysisWorkspace
        companyId="company-1"
        onNavigateToTenders={vi.fn()}
      />,
    );

    expect(await screen.findByRole("combobox", { name: "Select an existing tender" }))
      .toHaveValue("tender-1");
    expect(await screen.findByLabelText(/Upload corrigendum or revised tender PDF/))
      .toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Tender Compliance Assessment" })).toBeInTheDocument();
  });

  it("requires a source-verified approved baseline before enabling corrigendum review", async () => {
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/companies/company-1/tenders")) {
        return Promise.resolve(jsonResponse([tender]));
      }
      if (url.endsWith("/tender-1/documents")) {
        return Promise.resolve(jsonResponse([originalDocument]));
      }
      if (url.endsWith("/tender-1/requirements")) {
        return Promise.resolve(jsonResponse([]));
      }
      return Promise.resolve(jsonResponse([]));
    });

    render(
      <CorrigendumAnalysisWorkspace
        companyId="company-1"
        onNavigateToTenders={vi.fn()}
      />,
    );

    expect(await screen.findByText("Approve the original requirement baseline")).toBeInTheDocument();
    expect(screen.queryByLabelText(/Upload corrigendum or revised tender PDF/))
      .not.toBeInTheDocument();
  });
});
