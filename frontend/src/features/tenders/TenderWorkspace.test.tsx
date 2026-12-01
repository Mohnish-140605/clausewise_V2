import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { TenderRequirement } from "../../api/tenders";
import TenderWorkspace from "./TenderWorkspace";

const tender = {
  id: "tender-1",
  company_id: "company-1",
  title: "Road resurfacing",
  tender_number: "PWD-2026-01",
  procuring_entity: "Public Works Department",
  description: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const document = {
  id: "document-1",
  company_id: "company-1",
  tender_id: "tender-1",
  document_kind: "original",
  original_filename: "original.pdf",
  sha256: "a".repeat(64),
  size_bytes: 4096,
  content_type: "application/pdf",
  extraction_status: "completed",
  extraction_error: null,
  page_count: 3,
  current_job_id: "job-1",
  job_status: "completed",
  latest_analysis: {
    id: "analysis-1",
    status: "completed",
    findings: [
      {
        category: "analysis",
        status: "review_required",
        message: "Verify extracted candidates against the source.",
      },
      {
        category: "certificate",
        status: "not_found",
        message: "No explicit certificates were identified.",
      },
    ],
    page_count: 3,
    review_required: true,
    no_requirements_reviewed_at: null as string | null,
    error_code: null,
    error_message: null,
    created_at: "2026-01-01T00:00:00Z",
    completed_at: "2026-01-01T00:00:01Z",
  },
  created_at: "2026-01-01T00:00:00Z",
};

const requirement = {
  id: "requirement-1",
  tender_id: "tender-1",
  document_id: "document-1",
  analysis_run_id: "analysis-1",
  category: "financial",
  original_wording: "Minimum annual turnover shall be INR 50 lakh.",
  reviewed_wording: null,
  review_status: "pending" as const,
  reviewed_at: null,
  source_document: "original.pdf",
  source_page: 2,
  extraction_method: "rule_based",
  created_at: "2026-01-01T00:00:00Z",
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("tender workspace", () => {
  beforeEach(() => {
    let currentRequirement: TenderRequirement = { ...requirement };
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? "GET";
        if (url.endsWith("/companies/company-1/tenders") && method === "GET") {
          return Promise.resolve(jsonResponse([tender]));
        }
        if (url.endsWith("/tender-1/documents")) {
          return Promise.resolve(jsonResponse([document]));
        }
        if (url.endsWith("/tender-1/requirements")) {
          return Promise.resolve(jsonResponse([currentRequirement]));
        }
        if (url.endsWith("/requirements/requirement-1") && method === "PATCH") {
          const body = JSON.parse(String(init?.body)) as { reviewed_wording: string };
          currentRequirement = {
            ...currentRequirement,
            reviewed_wording: body.reviewed_wording,
          };
          return Promise.resolve(jsonResponse(currentRequirement));
        }
        if (url.endsWith("/requirements/requirement-1/review") && method === "POST") {
          const body = JSON.parse(String(init?.body)) as { decision: "approved" | "rejected" };
          currentRequirement = {
            ...currentRequirement,
            review_status: body.decision,
            reviewed_at: "2026-01-01T00:00:01Z",
          };
          return Promise.resolve(jsonResponse(currentRequirement));
        }
        return Promise.resolve(jsonResponse([]));
      }),
    );
  });

  it("shows tenders, extracted wording, source pages, and analysis findings", async () => {
    render(<TenderWorkspace companyId="company-1" />);

    expect(
      await screen.findByRole("heading", { name: "Road resurfacing" }),
    ).toBeInTheDocument();
    expect(
      await screen.findByText("Minimum annual turnover shall be INR 50 lakh."),
    ).toBeInTheDocument();
    expect(screen.getByText("Source: original.pdf · Page 2")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reject" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Edit" })).toBeInTheDocument();
    expect(screen.getByText(/No explicit certificates were identified/)).toBeInTheDocument();
    expect(screen.getByText("Processed — review")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reanalyze original PDF" })).not.toBeInTheDocument();
  });

  it("opens the requested tender so its original PDF can be uploaded", async () => {
    const requestedTender = {
      ...tender,
      id: "tender-2",
      title: "Supply of micro chips",
    };
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/companies/company-1/tenders")) {
        return Promise.resolve(jsonResponse([tender, requestedTender]));
      }
      if (url.endsWith("/tender-2/documents") || url.endsWith("/tender-2/requirements")) {
        return Promise.resolve(jsonResponse([]));
      }
      return Promise.resolve(jsonResponse([]));
    });

    render(
      <TenderWorkspace companyId="company-1" initialTenderId="tender-2" />,
    );

    expect(
      await screen.findByRole("heading", { name: "Supply of micro chips" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Original tender PDF")).toBeInTheDocument();
  });

  it("distinguishes tenders with duplicate titles and tender numbers", async () => {
    const duplicateTender = { ...tender, id: "tender-2" };
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/companies/company-1/tenders")) {
        return Promise.resolve(jsonResponse([tender, duplicateTender]));
      }
      if (url.endsWith("/tender-1/documents")) {
        return Promise.resolve(jsonResponse([document]));
      }
      if (url.endsWith("/tender-1/requirements")) {
        return Promise.resolve(jsonResponse([requirement]));
      }
      return Promise.resolve(jsonResponse([]));
    });

    render(<TenderWorkspace companyId="company-1" />);

    expect(
      await screen.findByRole("button", {
        name: (name) => name.includes("Record tender-1"),
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", {
        name: (name) => name.includes("Record tender-2"),
      }),
    ).toBeInTheDocument();
  });

  it("allows reanalysis of a completed original with no requirement candidates", async () => {
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/companies/company-1/tenders")) {
        return Promise.resolve(jsonResponse([tender]));
      }
      if (url.endsWith("/tender-1/documents/document-1/retry") && init?.method === "POST") {
        return Promise.resolve(jsonResponse(document, 202));
      }
      if (url.endsWith("/tender-1/documents")) {
        return Promise.resolve(jsonResponse([document]));
      }
      if (url.endsWith("/tender-1/requirements")) {
        return Promise.resolve(jsonResponse([]));
      }
      return Promise.resolve(jsonResponse([]));
    });

    render(<TenderWorkspace companyId="company-1" />);
    expect(
      await screen.findByText(/review every source page before confirming/i),
    ).toBeInTheDocument();
    await screen.findByText("original.pdf");
    fireEvent.click(screen.getByRole("button", { name: "Reanalyze original PDF" }));

    expect(await screen.findByText("Tender analysis started.")).toBeInTheDocument();
    expect(
      vi.mocked(fetch).mock.calls.some(
        ([url, init]) =>
          String(url).endsWith("/tender-1/documents/document-1/retry") &&
          init?.method === "POST",
      ),
    ).toBe(true);
  });

  it("requires explicit confirmation before accepting an empty analysis", async () => {
    let currentDocument = {
      ...document,
      latest_analysis: {
        ...document.latest_analysis,
        findings: [
          {
            category: "empty_result",
            status: "review_required",
            message:
              "The analysis returned no candidates, but a rule-based check flagged a possible requirement.",
          },
        ],
        no_requirements_reviewed_at: null as string | null,
      },
    };
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/companies/company-1/tenders")) {
        return Promise.resolve(jsonResponse([tender]));
      }
      if (url.endsWith("/tender-1/documents") && init?.method !== "POST") {
        return Promise.resolve(jsonResponse([currentDocument]));
      }
      if (url.endsWith("/tender-1/requirements")) {
        return Promise.resolve(jsonResponse([]));
      }
      if (
        url.endsWith("/documents/document-1/confirm-no-requirements") &&
        init?.method === "POST"
      ) {
        currentDocument = {
          ...currentDocument,
          latest_analysis: {
            ...currentDocument.latest_analysis,
            no_requirements_reviewed_at: "2026-01-01T00:00:02Z",
            review_required: false,
          },
        };
        return Promise.resolve(jsonResponse(currentDocument));
      }
      return Promise.resolve(jsonResponse([]));
    });

    render(<TenderWorkspace companyId="company-1" />);
    expect(await screen.findByText(/rule-based check is only a warning/i)).toBeInTheDocument();
    const confirmationButton = await screen.findByRole("button", {
      name: "I reviewed the source and confirm no requirements",
    });
    fireEvent.click(confirmationButton);

    expect(
      await screen.findByText("No requirements confirmed after human source review."),
    ).toBeInTheDocument();
    expect(
      vi.mocked(fetch).mock.calls.some(
        ([url, init]) =>
          String(url).endsWith("/documents/document-1/confirm-no-requirements") &&
          init?.method === "POST" &&
          JSON.parse(String(init.body)).confirmed === true,
      ),
    ).toBe(true);
  });

  it("edits a candidate while preserving its source, then approves it", async () => {
    render(<TenderWorkspace companyId="company-1" />);
    await screen.findByText("Source: original.pdf · Page 2");
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));

    const editor = screen.getByRole("textbox", { name: "Edit extracted requirement" });
    fireEvent.change(editor, {
      target: { value: "Annual turnover must be at least INR 50 lakh." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save edit" }));

    expect(await screen.findByText(/Edited wording:/)).toBeInTheDocument();
    expect(
      screen.getByText("Annual turnover must be at least INR 50 lakh."),
    ).toBeInTheDocument();
    expect(screen.getByText("Minimum annual turnover shall be INR 50 lakh.")).toBeInTheDocument();
    expect(screen.getByText("Source: original.pdf · Page 2")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(await screen.findByText("Verified requirement")).toBeInTheDocument();
    expect(screen.getByText("approved")).toBeInTheDocument();

    const requests = vi.mocked(fetch).mock.calls;
    expect(
      requests.some(
        ([url, init]) =>
          String(url).endsWith("/requirements/requirement-1") &&
          init?.method === "PATCH" &&
          JSON.parse(String(init.body)).reviewed_wording ===
            "Annual turnover must be at least INR 50 lakh.",
      ),
    ).toBe(true);
    expect(
      requests.some(
        ([url, init]) =>
          String(url).endsWith("/requirements/requirement-1/review") &&
          init?.method === "POST" &&
          JSON.parse(String(init.body)).decision === "approved",
      ),
    ).toBe(true);
  });

  it("rejects a candidate and removes its review actions", async () => {
    render(<TenderWorkspace companyId="company-1" />);
    await screen.findByText("Source: original.pdf · Page 2");

    fireEvent.click(screen.getByRole("button", { name: "Reject" }));

    expect(await screen.findByText(/Rejected — excluded from verified requirements/))
      .toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reject" })).not.toBeInTheDocument();
    expect(
      vi.mocked(fetch).mock.calls.some(
        ([url, init]) =>
          String(url).endsWith("/requirements/requirement-1/review") &&
          init?.method === "POST" &&
          JSON.parse(String(init.body)).decision === "rejected",
      ),
    ).toBe(true);
  });

  it("creates a tender and uploads its original PDF without a JSON content type", async () => {
    const newTender = { ...tender, id: "tender-2", title: "New bridge works" };
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/companies/company-1/tenders") && init?.method === "POST") {
        return Promise.resolve(jsonResponse(newTender, 201));
      }
      if (url.endsWith("/tender-2/documents") && init?.method === "POST") {
        return Promise.resolve(jsonResponse({ ...document, tender_id: "tender-2" }, 202));
      }
      if (url.endsWith("/tender-2/documents") || url.endsWith("/tender-2/requirements")) {
        return Promise.resolve(jsonResponse([]));
      }
      if (url.endsWith("/companies/company-1/tenders")) {
        return Promise.resolve(jsonResponse([]));
      }
      return Promise.resolve(jsonResponse([]));
    });

    render(<TenderWorkspace companyId="company-1" />);
    await screen.findByText("No tenders for this company yet.");
    fireEvent.change(screen.getByLabelText(/Tender title/), {
      target: { value: "New bridge works" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create tender" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Tender created.");
    await screen.findByLabelText("Original tender PDF");

    const pdf = new File(["%PDF-1.7"], "bridge.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Original tender PDF"), {
      target: { files: [pdf] },
    });

    expect(
      await screen.findByText(
        "Original tender PDF uploaded. Analysis is processing.",
        { exact: true },
      ),
    ).toBeInTheDocument();
    await waitFor(() => {
      const uploadCall = vi
        .mocked(fetch)
        .mock.calls.find(([url, init]) => String(url).endsWith("/tender-2/documents") && init?.method === "POST");
      expect(uploadCall).toBeDefined();
      expect(uploadCall?.[1]?.body).toBeInstanceOf(FormData);
      expect(new Headers(uploadCall?.[1]?.headers).has("Content-Type")).toBe(false);
    });
  });
});
