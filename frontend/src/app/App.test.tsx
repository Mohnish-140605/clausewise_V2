import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const user = {
  id: "user-1",
  email: "rohan@acmeinfra.in",
  full_name: "Rohan Deshmukh",
  created_at: "2026-01-01T00:00:00Z",
};

describe("v2 app authentication gate", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("signs in with an email OTP and enters the first-run workspace setup", async () => {
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/auth/request-otp")) {
        return Promise.resolve(jsonResponse({ email: user.email, expires_in_minutes: 10, delivery: "local_workspace", dev_otp_code: "123456" }));
      }
      if (url.endsWith("/auth/verify-otp")) {
        return Promise.resolve(jsonResponse({ access_token: "session-token", token_type: "bearer", expires_at: "2026-01-08T00:00:00Z", user, memberships: [] }));
      }
      if (url.endsWith("/companies")) return Promise.resolve(jsonResponse([]));
      return Promise.resolve(jsonResponse([]));
    }));

    render(<App />);
    fireEvent.change(screen.getByLabelText("Work email"), { target: { value: user.email } });
    fireEvent.click(screen.getByRole("button", { name: "Send verification code" }));
    fireEvent.click(await screen.findByRole("button", { name: "Verify & continue" }));

    expect(
      await screen.findByRole("heading", { name: "Create your company workspace" }),
    ).toBeInTheDocument();
    expect(window.localStorage.getItem("clausewise_auth_token")).toBe("session-token");
  });

  it("restores a valid session before loading company workspaces", async () => {
    window.localStorage.setItem("clausewise_auth_token", "saved-token");
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/auth/me")) return Promise.resolve(jsonResponse({ user, memberships: [] }));
      if (url.endsWith("/companies")) return Promise.resolve(jsonResponse([]));
      return Promise.resolve(jsonResponse([]));
    }));

    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "Create your company workspace" }),
    ).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith(expect.stringContaining("/auth/me"), expect.any(Object));
  });
});
