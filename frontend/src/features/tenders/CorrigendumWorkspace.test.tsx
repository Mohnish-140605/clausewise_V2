import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type {
  LatestTenderRequirement,
  TenderDocument,
  TenderRequirementChange,
} from "../../api/tenders";
import CorrigendumWorkspace from "./CorrigendumWorkspace";

const corrigendum: TenderDocument = {
  id: "corr-1",
  company_id: "company-1",
  tender_id: "tender-1",
  document_kind: "corrigendum",
  sequence_number: 1,
  original_filename: "corrigendum-1.pdf",
  sha256: "a".repeat(64),
  size_bytes: 4096,
  content_type: "application/pdf",
  extraction_status: "completed",
  extraction_error: null,
  page_count: 2,
  current_job_id: "job-1",
  job_status: "completed",
  latest_analysis: {
    id: "analysis-1",
    status: "completed",
    findings: [
      {
        category: "analysis",
        status: "review_required",
        message: "Verify detected changes before applying them.",
      },
    ],
    page_count: 2,
    review_required: true,
    error_code: null,
    error_message: null,
    created_at: "2026-01-01T00:00:00Z",
    completed_at: "2026-01-01T00:00:01Z",
  },
  created_at: "2026-01-01T00:00:00Z",
};

const financialChange: TenderRequirementChange = {
  id: "change-financial",
  tender_id: "tender-1",
  corrigendum_document_id: "corr-1",
  analysis_run_id: "analysis-1",
  category: "financial",
  change_type: "modified",
  lineage_id: "lineage-financial",
  baseline_requirement_id: "requirement-financial",
  baseline_change_id: null,
  correction_of_change_id: null,
  original_wording: "Minimum annual turnover shall be INR 50 lakh.",
  original_source_document: "original.pdf",
  original_source_page: 2,
  amended_wording: "Minimum annual turnover shall be INR 75 lakh.",
  reviewed_wording: null,
  source_wording:
    "Minimum annual turnover shall be INR 75 lakh. Annual turnover must be at least INR 75 lakh.",
  source_document: "corrigendum-1.pdf",
  source_page: 1,
  source_support_status: "verified",
  corrigendum_sequence: 1,
  review_status: "pending",
  reviewed_at: null,
  created_at: "2026-01-01T00:00:00Z",
};

const addedChange: TenderRequirementChange = {
  ...financialChange,
  id: "change-certificate",
  category: "certificate",
  change_type: "added",
  lineage_id: "lineage-certificate",
  baseline_requirement_id: null,
  original_wording: null,
  original_source_document: null,
  original_source_page: null,
  amended_wording: "Submit a valid GST certificate.",
  source_wording: "Submit a valid GST certificate.",
  source_support_status: "verified",
};

const baseLatest: LatestTenderRequirement[] = [
  {
    version_id: "requirement-financial",
    lineage_id: "lineage-financial",
    category: "financial",
    wording: "Minimum annual turnover shall be INR 50 lakh.",
    source_document: "original.pdf",
    source_page: 2,
    source_support_status: "verified",
    version_number: 1,
    last_change_type: null,
  },
];

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("corrigendum workspace", () => {
  beforeEach(() => {
    let changes = [{ ...financialChange }, { ...addedChange }];
    let history = changes.map((item) => ({ ...item }));
    let latest = [...baseLatest];

    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? "GET";
        if (url.endsWith("/latest-requirements")) {
          return Promise.resolve(jsonResponse(latest));
        }
        if (url.endsWith("/requirement-history")) {
          return Promise.resolve(jsonResponse(history));
        }
        if (url.endsWith("/corrigenda/corr-1/changes")) {
          return Promise.resolve(jsonResponse(changes));
        }
        if (url.endsWith("/corrigenda/corr-1/changes/change-financial") && method === "PATCH") {
          const body = JSON.parse(String(init?.body)) as { reviewed_wording: string };
          const edited = {
            ...financialChange,
            reviewed_wording: body.reviewed_wording,
          };
          changes = changes.map((item) => item.id === edited.id ? edited : item);
          history = history.map((item) => item.id === edited.id ? edited : item);
          return Promise.resolve(jsonResponse(edited));
        }
        if (url.includes("/changes/") && url.endsWith("/review") && method === "POST") {
          const changeId = url.split("/").at(-2);
          const body = JSON.parse(String(init?.body)) as { decision: "approved" | "rejected" };
          const updated = {
            ...changes.find((item) => item.id === changeId)!,
            review_status: body.decision,
            reviewed_at: "2026-01-01T00:00:02Z",
          };
          changes = changes.map((item) => item.id === updated.id ? updated : item);
          history = history.map((item) => item.id === updated.id ? updated : item);
          if (body.decision === "approved" && updated.change_type !== "removed") {
            latest = [
              {
                ...baseLatest[0],
                version_id: updated.id,
                wording: updated.reviewed_wording ?? updated.amended_wording ?? "",
                source_document: "corrigendum-1.pdf",
                source_page: updated.source_page,
                version_number: 2,
                last_change_type: updated.change_type === "added" ? "added" : "modified",
              },
            ];
          }
          return Promise.resolve(jsonResponse(updated));
        }
        if (url.endsWith("/corrigenda") && method === "POST") {
          return Promise.resolve(jsonResponse(corrigendum, 202));
        }
        return Promise.resolve(jsonResponse([]));
      }),
    );
  });

  it("compares source-cited changes and applies only reviewed decisions", async () => {
    const onRefresh = vi.fn().mockResolvedValue(undefined);
    render(
      <CorrigendumWorkspace
        companyId="company-1"
        tenderId="tender-1"
        corrigenda={[corrigendum]}
        baselineRevision="original-pending"
        onRefresh={onRefresh}
      />,
    );

    expect(
      await screen.findAllByText("Minimum annual turnover shall be INR 50 lakh."),
    ).toHaveLength(2);
    expect(screen.getByText("Original source: original.pdf · Page 2")).toBeInTheDocument();
    expect(
      screen.getAllByText("Corrigendum source: corrigendum-1.pdf · Page 1"),
    ).toHaveLength(2);
    expect(screen.getAllByText("Submit a valid GST certificate.")).toHaveLength(2);
    expect(screen.getByText("Verify detected changes before applying them.")).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: "Edit" })[0]);
    fireEvent.change(screen.getByRole("textbox", { name: "Edit proposed requirement" }), {
      target: { value: "Annual turnover must be at least INR 75 lakh." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save edit" }));
    expect(await screen.findByText("Change wording saved. Approve it to update the latest requirements."))
      .toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: "Approve" })[0]);
    expect(await screen.findByText("Verified change applied to requirement history"))
      .toBeInTheDocument();
    expect(
      await screen.findAllByText("Annual turnover must be at least INR 75 lakh."),
    ).toHaveLength(2);

    const certificateCard = screen
      .getAllByText("Submit a valid GST certificate.")[0]
      .closest("li");
    if (!certificateCard) throw new Error("The added requirement card was not rendered.");
    fireEvent.click(
      within(certificateCard).getByRole("button", { name: "Reject" }),
    );
    expect(await screen.findByText("Rejected — latest requirements unchanged")).toBeInTheDocument();
    await waitFor(() => expect(onRefresh).toHaveBeenCalled());
  });

  it("uploads a PDF and refreshes the processing status", async () => {
    const onRefresh = vi.fn().mockResolvedValue(undefined);
    render(
      <CorrigendumWorkspace
        companyId="company-1"
        tenderId="tender-1"
        corrigenda={[corrigendum]}
        baselineRevision="original-pending"
        onRefresh={onRefresh}
      />,
    );
    const file = new File(["%PDF-1.7"], "corrigendum-2.pdf", {
      type: "application/pdf",
    });
    fireEvent.change(screen.getByLabelText(/Upload corrigendum or revised tender PDF/), {
      target: { files: [file] },
    });

    expect(await screen.findByText("Corrigendum #1 uploaded for processing.")).toBeInTheDocument();
    expect(onRefresh).toHaveBeenCalledOnce();
    const uploadCall = vi.mocked(fetch).mock.calls.find(
      ([url, init]) => String(url).endsWith("/corrigenda") && init?.method === "POST",
    );
    expect(uploadCall?.[1]?.body).toBeInstanceOf(FormData);
    expect(new Headers(uploadCall?.[1]?.headers).has("Content-Type")).toBe(false);
  });

  it("refreshes the approved baseline after an original requirement is reviewed", async () => {
    let latest: LatestTenderRequirement[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/latest-requirements")) {
          return Promise.resolve(jsonResponse(latest));
        }
        return Promise.resolve(jsonResponse([]));
      }),
    );
    const onRefresh = vi.fn().mockResolvedValue(undefined);
    const { rerender } = render(
      <CorrigendumWorkspace
        companyId="company-1"
        tenderId="tender-1"
        corrigenda={[]}
        baselineRevision="requirement-1:pending:"
        onRefresh={onRefresh}
      />,
    );

    expect(
      await screen.findByText("Approve original tender requirements to establish the current set."),
    ).toBeInTheDocument();

    latest = [...baseLatest];
    rerender(
      <CorrigendumWorkspace
        companyId="company-1"
        tenderId="tender-1"
        corrigenda={[]}
        baselineRevision="requirement-1:approved:2026-01-01T00:00:02Z"
        onRefresh={onRefresh}
      />,
    );

    expect(
      await screen.findByText("Minimum annual turnover shall be INR 50 lakh."),
    ).toBeInTheDocument();
  });

  it("blocks retry until the original baseline has an approved requirement", async () => {
    let latest: LatestTenderRequirement[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/latest-requirements")) {
          return Promise.resolve(jsonResponse(latest));
        }
        return Promise.resolve(jsonResponse([]));
      }),
    );
    const failedCorrigendum: TenderDocument = {
      ...corrigendum,
      extraction_status: "failed",
      extraction_error: "A modified or removed requirement must reference a current approved version.",
    };
    const onRefresh = vi.fn().mockResolvedValue(undefined);
    const { rerender } = render(
      <CorrigendumWorkspace
        companyId="company-1"
        tenderId="tender-1"
        corrigenda={[failedCorrigendum]}
        baselineRevision="original-pending"
        onRefresh={onRefresh}
      />,
    );

    expect(
      await screen.findByText(
        "Approve at least one original tender requirement before retrying this corrigendum.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry processing" })).toBeDisabled();

    latest = [...baseLatest];
    rerender(
      <CorrigendumWorkspace
        companyId="company-1"
        tenderId="tender-1"
        corrigenda={[failedCorrigendum]}
        baselineRevision="original-approved"
        onRefresh={onRefresh}
      />,
    );
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Retry processing" })).toBeEnabled(),
    );
  });

  it("creates a separately reviewed correction without changing the unsupported approval", async () => {
    const invalidChange: TenderRequirementChange = {
      ...financialChange,
      review_status: "approved",
      source_support_status: "insufficient",
      amended_wording:
        "Minimum annual turnover shall be INR 1 crore. Submit audited financial statements.",
      source_wording: "Minimum annual turnover shall be INR 1 crore.",
    };
    const correction: TenderRequirementChange = {
      ...invalidChange,
      id: "change-correction",
      category: "supporting_document",
      change_type: "added",
      correction_of_change_id: invalidChange.id,
      lineage_id: "lineage-supporting-document",
      baseline_requirement_id: null,
      baseline_change_id: null,
      original_wording: null,
      original_source_document: null,
      original_source_page: null,
      amended_wording: "Submit audited financial statements.",
      reviewed_wording: null,
      source_wording: "Submit audited financial statements.",
      source_support_status: "verified",
      review_status: "pending",
    };
    let history = [invalidChange];
    let changes = [invalidChange];
    const onRefresh = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = init?.method ?? "GET";
        if (url.endsWith("/latest-requirements")) {
          return Promise.resolve(jsonResponse(baseLatest));
        }
        if (url.endsWith("/requirement-history")) {
          return Promise.resolve(jsonResponse(history));
        }
        if (url.endsWith("/corrigenda/corr-1/changes")) {
          return Promise.resolve(jsonResponse(changes));
        }
        if (url.endsWith("/corrections") && method === "POST") {
          const body = JSON.parse(String(init?.body)) as {
            category: string;
            change_type: string;
            wording: string;
            source_wording: string;
            source_page: number;
          };
          expect(body).toEqual({
            category: "supporting_document",
            change_type: "added",
            wording: "Submit audited financial statements.",
            source_wording: "Submit audited financial statements.",
            source_page: 1,
          });
          history = [...history, correction];
          changes = [...changes, correction];
          return Promise.resolve(jsonResponse(correction, 201));
        }
        return Promise.resolve(jsonResponse([]));
      }),
    );

    render(
      <CorrigendumWorkspace
        companyId="company-1"
        tenderId="tender-1"
        corrigenda={[corrigendum]}
        baselineRevision="original-approved"
        onRefresh={onRefresh}
      />,
    );

    expect(await screen.findByText("Historical approval retained; unsupported wording is excluded"))
      .toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Propose correction" }));
    fireEvent.change(screen.getByLabelText("Requirement category"), {
      target: { value: "supporting_document" },
    });
    fireEvent.change(screen.getByLabelText("Correction type"), {
      target: { value: "added" },
    });
    fireEvent.change(screen.getByLabelText("Exact requirement wording"), {
      target: { value: "Submit audited financial statements." },
    });
    fireEvent.change(screen.getByLabelText("Exact source wording"), {
      target: { value: "Submit audited financial statements." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create pending correction" }));

    expect(
      await screen.findByText(
        "Correction saved as a separate pending candidate. The existing approved change was not modified.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("Added · pending")).toBeInTheDocument();
    expect(screen.getByText("Latest approved requirements")).toBeInTheDocument();
    expect(onRefresh).toHaveBeenCalledOnce();
  });
});
