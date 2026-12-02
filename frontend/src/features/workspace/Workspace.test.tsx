import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import Workspace from "./Workspace";

const company = {
  id: "company-1",
  name: "Northstar Works",
  industry: "Engineering",
  registration_number: null,
  website: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("company-first workspace", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(jsonResponse([]))),
    );
  });

  it("uses company registration as the first screen when no workspaces exist", async () => {
    render(<Workspace />);

    expect(await screen.findByRole("heading", { name: "Register your company" })).toBeInTheDocument();
    expect(screen.getAllByRole("textbox")).toHaveLength(2);
    expect(screen.getByLabelText(/Company name/)).toBeRequired();
    expect(screen.getByLabelText(/Industry/)).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Workspace" })).not.toBeInTheDocument();
  });

  it("persists registration through the API and navigates to Dashboard", async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce(jsonResponse([]))
      .mockResolvedValueOnce(jsonResponse(company, 201));

    render(<Workspace />);
    await screen.findByRole("heading", { name: "Register your company" });
    fireEvent.change(screen.getByLabelText(/Company name/), {
      target: { value: "Northstar Works" },
    });
    fireEvent.change(screen.getByLabelText(/Industry/), {
      target: { value: "Engineering" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create company workspace" }));

    expect(await screen.findByRole("heading", { name: "Welcome back, Rohan" })).toBeInTheDocument();
    expect(await screen.findByText("Northstar Works was registered successfully.")).toBeInTheDocument();
    expect(screen.getByText("Northstar Works", { selector: ".header-company-identity strong" }))
      .toBeInTheDocument();
    expect(screen.getByText("Engineering", { selector: ".header-company-identity span" }))
      .toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining("/companies"),
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ name: "Northstar Works", industry: "Engineering" }),
      }),
    );
  });

  it("shows all primary sections and marks the active navigation item", async () => {
    vi.mocked(fetch).mockResolvedValueOnce(jsonResponse([company]));

    render(<Workspace />);
    await screen.findByRole("heading", { name: "Welcome back, Rohan" });

    const dashboard = screen.getByRole("button", { name: "Home" });
    expect(dashboard).toHaveAttribute("aria-current", "page");
    const evidence = screen.getByRole("button", { name: "Evidence Vault" });
    const tenders = screen.getByRole("button", { name: "Tenders" });
    const activity = screen.getByRole("button", { name: "Activity & Agents" });

    fireEvent.click(evidence);
    expect(evidence).toHaveAttribute("aria-current", "page");
    expect(await screen.findByRole("heading", { name: "Company evidence" })).toBeInTheDocument();

    fireEvent.click(tenders);
    expect(tenders).toHaveAttribute("aria-current", "page");
    expect(await screen.findByRole("heading", { name: "Tenders" })).toBeInTheDocument();

    fireEvent.click(activity);
    expect(activity).toHaveAttribute("aria-current", "page");
    expect(await screen.findByRole("heading", { name: "Workflow Activity" }))
      .toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Agent activity/ }));
    expect(await screen.findByRole("dialog", { name: "Agent Activity" })).toBeInTheDocument();
  });

  it("allows switching companies when more than one exists", async () => {
    const secondCompany = {
      ...company,
      id: "company-2",
      name: "Harbor Civil",
      industry: "Construction",
    };
    vi.mocked(fetch).mockResolvedValueOnce(jsonResponse([company, secondCompany]));

    render(<Workspace />);
    const companySelect = await screen.findByRole("combobox", { name: "Switch company" });
    expect(screen.getByText("Northstar Works", { selector: ".header-company-identity strong" }))
      .toBeInTheDocument();

    fireEvent.change(companySelect, { target: { value: "company-2" } });

    await waitFor(() => {
      expect(screen.getByText("Harbor Civil", { selector: ".header-company-identity strong" }))
        .toBeInTheDocument();
    });
    expect(screen.getByText("Construction", { selector: ".header-company-identity span" }))
      .toBeInTheDocument();
  });

  it("registers another company through the secondary action", async () => {
    vi.mocked(fetch).mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/companies") && init?.method === "POST") {
        return Promise.resolve(
          jsonResponse({ ...company, id: "company-2", name: "Harbor Civil" }, 201),
        );
      }
      if (url.endsWith("/companies")) return Promise.resolve(jsonResponse([company]));
      return Promise.resolve(jsonResponse([]));
    });

    render(<Workspace />);
    await screen.findByRole("heading", { name: "Welcome back, Rohan" });
    fireEvent.click(screen.getByRole("button", { name: "Register company" }));
    fireEvent.change(screen.getByLabelText(/Company name/), {
      target: { value: "Harbor Civil" },
    });
    fireEvent.change(screen.getByLabelText(/Industry/), {
      target: { value: "Construction" },
    });
    fireEvent.click(
      within(screen.getByRole("dialog")).getByRole("button", { name: "Register company" }),
    );

    expect(await screen.findByText("Harbor Civil", { selector: ".header-company-identity strong" }))
      .toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Home" })).toHaveAttribute("aria-current", "page");
  });

  it("displays API errors and can retry loading companies", async () => {
    vi.mocked(fetch)
      .mockRejectedValueOnce(new Error("API unavailable"))
      .mockResolvedValueOnce(jsonResponse([company]));

    render(<Workspace />);
    expect(await screen.findByRole("alert")).toHaveTextContent("API unavailable");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Welcome back, Rohan" })).toBeInTheDocument();
    });
  });
});
