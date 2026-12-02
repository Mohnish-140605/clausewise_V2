import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { CompanyDocument, CompanyEvidence } from "../../api/companyEvidence";
import CompanyEvidenceWorkspace from "./CompanyEvidenceWorkspace";

const document: CompanyDocument = {
  id: "document-1",
  company_id: "company-1",
  original_filename: "business-profile.pdf",
  sha256: "a".repeat(64),
  size_bytes: 4096,
  content_type: "application/pdf",
  extraction_status: "completed",
  extraction_error: null,
  page_count: 2,
  current_job_id: "job-1",
  job_status: "completed",
  latest_run: {
    id: "run-1",
    status: "completed",
    evidence_count: 2,
    page_count: 2,
    error_code: null,
    error_message: null,
    created_at: "2026-01-01T00:00:00Z",
    completed_at: "2026-01-01T00:00:01Z",
  },
  created_at: "2026-01-01T00:00:00Z",
};

const initialEvidence: CompanyEvidence[] = [
  {
    id: "evidence-1",
    company_id: "company-1",
    document_id: "document-1",
    run_id: "run-1",
    category: "financial",
    extracted_value: "INR 75 lakh",
    financial_year: "FY 2024-25",
    validity_period: null,
    source_wording: "Annual turnover was INR 75 lakh for FY 2024-25.",
    source_page: 1,
    extraction_status: "explicit",
    reviewed_value: null,
    review_status: "pending",
    reviewed_at: null,
    source_document: "business-profile.pdf",
    effective_value: null,
    created_at: "2026-01-01T00:00:00Z",
  },
  {
    id: "evidence-2",
    company_id: "company-1",
    document_id: "document-1",
    run_id: "run-1",
    category: "certificate",
    extracted_value: "ISO 9001",
    financial_year: null,
    validity_period: "valid until 31 March 2027",
    source_wording: "ISO 9001 certificate valid until 31 March 2027.",
    source_page: 2,
    extraction_status: "uncertain",
    reviewed_value: null,
    review_status: "pending",
    reviewed_at: null,
    source_document: "business-profile.pdf",
    effective_value: null,
    created_at: "2026-01-01T00:00:00Z",
  },
];

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("company evidence workspace", () => {
  beforeEach(() => {
    let evidence = initialEvidence.map((item) => ({ ...item }));
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:business-profile");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? "GET";
        if (url.endsWith("/companies/company-1/documents") && method === "GET") {
          return Promise.resolve(jsonResponse([document]));
        }
        if (url.endsWith("/companies/company-1/evidence") && method === "GET") {
          return Promise.resolve(jsonResponse(evidence));
        }
        if (url.endsWith("/documents/document-1/file")) {
          return Promise.resolve({ ok: true, blob: async () => new Blob(["pdf"]) } as Response);
        }
        if (url.endsWith("/evidence/evidence-1") && method === "PATCH") {
          const body = JSON.parse(String(init?.body)) as { reviewed_value: string };
          evidence = evidence.map((item) =>
            item.id === "evidence-1"
              ? {
                  ...item,
                  reviewed_value: body.reviewed_value,
                  effective_value: null,
                }
              : item,
          );
          return Promise.resolve(jsonResponse(evidence[0]));
        }
        if (url.endsWith("/evidence/evidence-1/review") && method === "POST") {
          evidence = evidence.map((item) =>
            item.id === "evidence-1"
              ? {
                  ...item,
                  review_status: "approved",
                  reviewed_at: "2026-01-01T00:00:02Z",
                  effective_value: item.reviewed_value ?? item.extracted_value,
                }
              : item,
          );
          return Promise.resolve(jsonResponse(evidence[0]));
        }
        if (url.endsWith("/evidence/evidence-2/review") && method === "POST") {
          evidence = evidence.map((item) =>
            item.id === "evidence-2"
              ? {
                  ...item,
                  review_status: "rejected",
                  reviewed_at: "2026-01-01T00:00:02Z",
                }
              : item,
          );
          return Promise.resolve(jsonResponse(evidence[1]));
        }
        return Promise.resolve(jsonResponse([]));
      }),
    );
  });

  it("shows source pages and supports edit, approve, reject, and persisted reload", async () => {
    const view = render(<CompanyEvidenceWorkspace companyId="company-1" />);

    expect(await screen.findByText("INR 75 lakh")).toBeInTheDocument();
    expect(screen.getByText("Source: business-profile.pdf · Page 1")).toBeInTheDocument();
    expect(screen.getByText("FY 2024-25")).toBeInTheDocument();
    expect(screen.getByText("Uncertain")).toBeInTheDocument();
    expect(await screen.findByTitle("Original PDF: business-profile.pdf"))
      .toHaveAttribute("src", "blob:business-profile");
    fireEvent.click(screen.getAllByRole("button", { name: /View cited page/ })[1]);
    expect(screen.getByTitle("Original PDF: business-profile.pdf"))
      .toHaveAttribute("src", "blob:business-profile#page=2");

    fireEvent.click(screen.getAllByRole("button", { name: "Edit" })[0]);
    fireEvent.change(screen.getByRole("textbox", { name: "Edit extracted information" }), {
      target: { value: "Audited turnover INR 75 lakh" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save edit" }));
    expect(
      await screen.findByText(
        (_, element) =>
          element?.tagName === "P" &&
          (element.textContent?.includes("Audited turnover INR 75 lakh") ?? false),
      ),
    ).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: "Approve" })[0]);
    expect(
      await screen.findByText("Verified company evidence: Audited turnover INR 75 lakh"),
    ).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: "Reject" })[0]);
    expect(
      await screen.findByText("Rejected — excluded from verified company evidence."),
    ).toBeInTheDocument();

    view.unmount();
    render(<CompanyEvidenceWorkspace companyId="company-1" />);
    expect(
      await screen.findByText("Verified company evidence: Audited turnover INR 75 lakh"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Rejected — excluded from verified company evidence."),
    ).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining("/companies/company-1/evidence"),
      expect.objectContaining({ headers: { "Content-Type": "application/json" } }),
    );
  });

  it("uploads multiple selected company PDFs", async () => {
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/companies/company-1/documents") && init?.method === "POST") {
        return Promise.resolve(jsonResponse(document, 202));
      }
      if (url.endsWith("/companies/company-1/documents")) {
        return Promise.resolve(jsonResponse([]));
      }
      if (url.endsWith("/companies/company-1/evidence")) {
        return Promise.resolve(jsonResponse([]));
      }
      return Promise.resolve(jsonResponse([]));
    });

    render(<CompanyEvidenceWorkspace companyId="company-1" />);
    await screen.findByText("No company documents uploaded yet.");
    const fileInput = screen.getByLabelText("Company PDFs");
    const files = [
      new File(["one"], "one.pdf", { type: "application/pdf" }),
      new File(["two"], "two.pdf", { type: "application/pdf" }),
    ];
    fireEvent.change(fileInput, { target: { files } });
    fireEvent.click(screen.getByRole("button", { name: "Upload 2 documents" }));

    await waitFor(() => {
      const uploadCalls = vi.mocked(fetch).mock.calls.filter(
        ([url, init]) =>
          String(url).endsWith("/companies/company-1/documents") &&
          init?.method === "POST",
      );
      expect(uploadCalls).toHaveLength(2);
    });
    expect(await screen.findByRole("status")).toHaveTextContent(
      "2 documents uploaded for evidence extraction.",
    );
  });

  it("shows failed extraction errors and can retry the company document", async () => {
    let currentDocument: CompanyDocument = {
      ...document,
      extraction_status: "failed",
      extraction_error: "Ollama is unavailable.",
      job_status: "failed",
      latest_run: {
        ...document.latest_run!,
        status: "failed",
        error_code: "provider_unavailable",
        error_message: "Ollama is unavailable.",
      },
    };
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/documents/document-1/retry") && init?.method === "POST") {
        currentDocument = {
          ...currentDocument,
          extraction_status: "processing",
          extraction_error: null,
        };
        return Promise.resolve(jsonResponse(currentDocument, 202));
      }
      if (url.endsWith("/companies/company-1/documents") && init?.method === "POST") {
        currentDocument = {
          ...currentDocument,
          extraction_status: "processing",
          extraction_error: null,
        };
        return Promise.resolve(jsonResponse(currentDocument, 202));
      }
      if (url.endsWith("/companies/company-1/documents")) {
        return Promise.resolve(jsonResponse([currentDocument]));
      }
      if (url.endsWith("/companies/company-1/evidence")) {
        return Promise.resolve(jsonResponse([]));
      }
      return Promise.resolve(jsonResponse([]));
    });

    render(<CompanyEvidenceWorkspace companyId="company-1" />);
    expect(await screen.findByText("Ollama is unavailable.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry extraction" }));

    expect(await screen.findByText("Evidence extraction retry started.")).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining("/companies/company-1/documents/document-1/retry"),
      expect.objectContaining({ method: "POST" }),
    );
  });
});
