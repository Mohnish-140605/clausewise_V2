import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { createCompany, listCompanies } from "../../api/companies";
import type { Company } from "../../api/companies";
import CompanyDashboard from "./CompanyDashboard";
import CompanyEvidenceWorkspace from "./CompanyEvidenceWorkspace";
import AgentMonitoringPage from "./AgentMonitoringPage";
import type { AgentId, MonitoringPage } from "./AgentMonitoringPage";
import CorrigendumAnalysisWorkspace from "../tenders/CorrigendumAnalysisWorkspace";
import TenderWorkspace from "../tenders/TenderWorkspace";

type LoadState = "loading" | "ready" | "error";
type WorkspacePage = "dashboard" | "evidence" | "tenders" | "corrigendum" | MonitoringPage;

const navigationItems: { id: WorkspacePage; label: string }[] = [
  { id: "dashboard", label: "Dashboard" },
  { id: "evidence", label: "Company Evidence" },
  { id: "tenders", label: "Company Tenders" },
  { id: "corrigendum", label: "Corrigendum Analysis" },
];

const agentNavigationItems: { id: AgentId; label: string }[] = [
  { id: "company-evidence", label: "Company Evidence Agent" },
  { id: "tender-analysis", label: "Tender Analysis Agent" },
  { id: "corrigendum-analysis", label: "Corrigendum Analysis Agent" },
  { id: "compliance", label: "Compliance Assessment Engine" },
];

function isMonitoringPage(page: WorkspacePage): page is MonitoringPage {
  return (
    page === "company-evidence" ||
    page === "tender-analysis" ||
    page === "corrigendum-analysis" ||
    page === "compliance" ||
    page === "workflow-activity"
  );
}

export default function Workspace() {
  const [companies, setCompanies] = useState<Company[]>([]);
  const [selectedCompanyId, setSelectedCompanyId] = useState("");
  const [companyName, setCompanyName] = useState("");
  const [industry, setIndustry] = useState("");
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isCreateDialogOpen, setIsCreateDialogOpen] = useState(false);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [success, setSuccess] = useState("");
  const [activePage, setActivePage] = useState<WorkspacePage>("dashboard");
  const [tenderToOpenId, setTenderToOpenId] = useState<string | null>(null);

  async function loadCompanies() {
    setLoadState("loading");
    setLoadError("");
    try {
      const loaded = await listCompanies();
      setCompanies(loaded);
      setSelectedCompanyId((current) =>
        loaded.some((company) => company.id === current)
          ? current
          : (loaded[0]?.id ?? ""),
      );
      setLoadState("ready");
    } catch (reason) {
      setLoadState("error");
      setLoadError(reason instanceof Error ? reason.message : "Could not load companies.");
    }
  }

  useEffect(() => {
    void loadCompanies();
  }, []);

  async function handleCreateCompany(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsSubmitting(true);
    setError("");
    setSuccess("");
    try {
      const company = await createCompany({
        name: companyName.trim(),
        ...(industry.trim() ? { industry: industry.trim() } : {}),
      });
      setCompanies((current) =>
        [...current, company].sort((left, right) => left.name.localeCompare(right.name)),
      );
      setSelectedCompanyId(company.id);
      setCompanyName("");
      setIndustry("");
      setActivePage("dashboard");
      setIsCreateDialogOpen(false);
      setSuccess(`${company.name} was registered successfully.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not register the company.");
    } finally {
      setIsSubmitting(false);
    }
  }

  const selectedCompany = companies.find(
    (company) => company.id === selectedCompanyId,
  );
  const hasCompany = loadState === "ready" && companies.length > 0;
  const isRegistrationScreen = loadState === "ready" && companies.length === 0;

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="ClauseWise home">
          <span className="brand-mark" aria-hidden="true">
            C
          </span>
          ClauseWise
        </a>
        {selectedCompany && (
          <div className="header-company">
            <div className="header-company-identity" aria-live="polite">
              <strong>{selectedCompany.name}</strong>
              <span>{selectedCompany.industry || "Industry not specified"}</span>
            </div>
            <div className="header-actions">
              {companies.length > 1 && (
                <div className="company-context">
                  <label htmlFor="company-select">Switch company</label>
                  <select
                    id="company-select"
                    value={selectedCompanyId}
                    onChange={(event) => {
                      setSelectedCompanyId(event.target.value);
                      setActivePage("dashboard");
                      setTenderToOpenId(null);
                      setSuccess("");
                    }}
                  >
                    {companies.map((company) => (
                      <option key={company.id} value={company.id}>
                        {company.name}
                      </option>
                    ))}
                  </select>
                </div>
              )}
              <button
                className="button button-secondary create-company-trigger"
                type="button"
                onClick={() => {
                  setError("");
                  setIsCreateDialogOpen(true);
                }}
              >
                Register company
              </button>
            </div>
          </div>
        )}
      </header>

      {hasCompany && selectedCompany ? (
        <div className="workspace-layout">
          <aside className="workspace-sidebar">
            <p className="sidebar-label">Company workspace</p>
            <nav aria-label="Workspace" className="workspace-navigation">
              {navigationItems.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={`workspace-navigation-item${activePage === item.id ? " is-active" : ""}`}
                  aria-current={activePage === item.id ? "page" : undefined}
                  onClick={() => {
                    setActivePage(item.id);
                    setSuccess("");
                  }}
                >
                  {item.label}
                </button>
              ))}
            </nav>
            <p className="sidebar-label sidebar-section-label">AI Agents</p>
            <nav aria-label="AI Agents" className="workspace-navigation agent-navigation">
              {agentNavigationItems.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={`workspace-navigation-item${activePage === item.id ? " is-active" : ""}`}
                  aria-current={activePage === item.id ? "page" : undefined}
                  onClick={() => {
                    setActivePage(item.id);
                    setSuccess("");
                  }}
                >
                  {item.label}
                </button>
              ))}
            </nav>
            <nav aria-label="Workflow monitoring" className="workflow-navigation">
              <button
                type="button"
                className={`workspace-navigation-item${activePage === "workflow-activity" ? " is-active" : ""}`}
                aria-current={activePage === "workflow-activity" ? "page" : undefined}
                onClick={() => {
                  setActivePage("workflow-activity");
                  setSuccess("");
                }}
              >
                Workflow Activity
              </button>
            </nav>
            <p className="workspace-note">
              Development workspace only. Company selection does not authenticate
              or authorize users.
            </p>
          </aside>

          <main className="workspace-main">
            {success && (
              <p className="form-message form-success" role="status">
                {success}
              </p>
            )}
            {activePage === "dashboard" && (
              <CompanyDashboard
                companyId={selectedCompanyId}
                company={selectedCompany}
                onNavigate={setActivePage}
              />
            )}
            {activePage === "evidence" && (
              <CompanyEvidenceWorkspace companyId={selectedCompanyId} />
            )}
            {activePage === "tenders" && (
              <TenderWorkspace
                companyId={selectedCompanyId}
                initialTenderId={tenderToOpenId}
              />
            )}
            {activePage === "corrigendum" && (
              <CorrigendumAnalysisWorkspace
                companyId={selectedCompanyId}
                onNavigateToTenders={() => setActivePage("tenders")}
              />
            )}
            {isMonitoringPage(activePage) && (
              <AgentMonitoringPage
                companyId={selectedCompanyId}
                page={activePage}
                onNavigate={setActivePage}
                onOpenTender={(tenderId) => {
                  setTenderToOpenId(tenderId);
                  setActivePage("tenders");
                }}
              />
            )}
          </main>
        </div>
      ) : (
        <main className="registration-main">
          {loadState === "loading" && (
            <p role="status" className="notice">Loading company workspaces…</p>
          )}
          {loadState === "error" && (
            <div className="notice notice-error" role="alert">
              <span>{loadError}</span>
              <button
                className="button button-secondary"
                type="button"
                onClick={() => void loadCompanies()}
              >
                Try again
              </button>
            </div>
          )}
          {isRegistrationScreen && (
            <section className="registration-page" aria-labelledby="registration-title">
              <p className="eyebrow">Company registration</p>
              <h1 id="registration-title">Register your company</h1>
              <p className="lede">
                Create a company workspace to organize evidence and tender analysis.
              </p>
              <CompanyRegistrationForm
                companyName={companyName}
                industry={industry}
                isSubmitting={isSubmitting}
                error={error}
                submitLabel="Create company workspace"
                onCompanyNameChange={setCompanyName}
                onIndustryChange={setIndustry}
                onSubmit={handleCreateCompany}
              />
            </section>
          )}
        </main>
      )}

      {isCreateDialogOpen && hasCompany && (
        <div className="dialog-backdrop">
          <section
            className="create-company-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="register-another-title"
          >
            <div className="dialog-heading">
              <div>
                <p className="eyebrow">Company registration</p>
                <h2 id="register-another-title">Register another company</h2>
                <p>Add a separate company workspace.</p>
              </div>
              <button
                className="dialog-close"
                type="button"
                aria-label="Close company registration form"
                onClick={() => setIsCreateDialogOpen(false)}
              >
                ×
              </button>
            </div>
            <CompanyRegistrationForm
              companyName={companyName}
              industry={industry}
              isSubmitting={isSubmitting}
              error={error}
              submitLabel="Register company"
              onCompanyNameChange={setCompanyName}
              onIndustryChange={setIndustry}
              onSubmit={handleCreateCompany}
              onCancel={() => setIsCreateDialogOpen(false)}
            />
          </section>
        </div>
      )}
    </div>
  );
}

interface CompanyRegistrationFormProps {
  companyName: string;
  industry: string;
  isSubmitting: boolean;
  error: string;
  submitLabel: string;
  onCompanyNameChange: (value: string) => void;
  onIndustryChange: (value: string) => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  onCancel?: () => void;
}

function CompanyRegistrationForm({
  companyName,
  industry,
  isSubmitting,
  error,
  submitLabel,
  onCompanyNameChange,
  onIndustryChange,
  onSubmit,
  onCancel,
}: CompanyRegistrationFormProps) {
  const idPrefix = onCancel ? "additional-company" : "new-company";
  return (
    <form className="registration-form" onSubmit={onSubmit}>
      <label className="field-label" htmlFor={`${idPrefix}-name`}>
        Company name <span aria-hidden="true">*</span>
      </label>
      <input
        id={`${idPrefix}-name`}
        name="companyName"
        value={companyName}
        onChange={(event) => onCompanyNameChange(event.target.value)}
        maxLength={200}
        placeholder="e.g. Acme Infrastructure Ltd."
        required
      />

      <label className="field-label" htmlFor={`${idPrefix}-industry`}>
        Industry <span className="optional">(optional)</span>
      </label>
      <input
        id={`${idPrefix}-industry`}
        name="industry"
        value={industry}
        onChange={(event) => onIndustryChange(event.target.value)}
        maxLength={120}
        placeholder="e.g. Construction"
      />

      {error && <p className="form-message form-error" role="alert">{error}</p>}
      <div className={onCancel ? "dialog-actions" : ""}>
        {onCancel && (
          <button
            className="button button-secondary"
            type="button"
            onClick={onCancel}
          >
            Cancel
          </button>
        )}
        <button
          className={`button button-primary${onCancel ? " dialog-submit" : ""}`}
          type="submit"
          disabled={isSubmitting || !companyName.trim()}
        >
          {isSubmitting ? "Registering…" : submitLabel}
        </button>
      </div>
    </form>
  );
}
