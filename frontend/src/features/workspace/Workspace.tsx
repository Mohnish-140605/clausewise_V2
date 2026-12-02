import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { getMe, logout } from "../../api/auth";
import type { AuthMeResponse } from "../../api/auth";
import { clearAuthToken } from "../../api/client";
import { createCompany, listCompanies, updateCompany } from "../../api/companies";
import type { Company } from "../../api/companies";
import ClauseWiseLogo from "../../components/ClauseWiseLogo";
import CorrigendumAnalysisWorkspace from "../tenders/CorrigendumAnalysisWorkspace";
import TenderWorkspace from "../tenders/TenderWorkspace";
import AgentActivityDrawer from "./AgentActivityDrawer";
import AgentMonitoringPage from "./AgentMonitoringPage";
import type { MonitoringPage } from "./AgentMonitoringPage";
import CompanyDashboard from "./CompanyDashboard";
import CompanyEvidenceWorkspace from "./CompanyEvidenceWorkspace";
import ProjectFlowPage from "./ProjectFlowPage";
import { listSystemModels, setActiveSystemModel } from "../../api/system";
import TeamDialog from "./TeamDialog";

type LoadState = "loading" | "ready" | "error";
type WorkspacePage =
  | "dashboard"
  | "evidence"
  | "tenders"
  | "corrigendum"
  | "project-flow"
  | "company-profile"
  | MonitoringPage;

interface WorkspaceProps {
  auth?: AuthMeResponse;
  onAuthChanged?: (auth: AuthMeResponse | null) => void;
}

const mainNavigationItems: { id: WorkspacePage; label: string; icon: string }[] = [
  { id: "dashboard", label: "Dashboard", icon: "dashboard" },
  { id: "project-flow", label: "How to Use · Flow", icon: "route" },
  { id: "evidence", label: "Company Evidence", icon: "folder_shared" },
  { id: "tenders", label: "Company Tenders", icon: "description" },
  { id: "corrigendum", label: "Corrigendum Analysis", icon: "compare_arrows" },
];

const aiNavigationItems: { id: MonitoringPage; label: string; icon: string }[] = [
  { id: "company-evidence", label: "Company Evidence Agent", icon: "fact_check" },
  { id: "tender-analysis", label: "Tender Analysis Agent", icon: "document_scanner" },
  { id: "corrigendum-analysis", label: "Corrigendum Agent", icon: "difference" },
  { id: "compliance", label: "Compliance Engine", icon: "rule" },
];

const pageTitles: Record<WorkspacePage, string> = {
  dashboard: "Dashboard",
  "project-flow": "How to Use · Project Flow",
  evidence: "Company Evidence",
  tenders: "Company Tenders",
  corrigendum: "Corrigendum Analysis",
  "company-evidence": "Company Evidence Agent",
  "tender-analysis": "Tender Analysis Agent",
  "corrigendum-analysis": "Corrigendum Agent",
  compliance: "Compliance Engine",
  "workflow-activity": "Workflow Activity",
  "company-profile": "Company Profile",
};

function isMonitoringPage(page: WorkspacePage): page is MonitoringPage {
  return (
    page === "company-evidence" ||
    page === "tender-analysis" ||
    page === "corrigendum-analysis" ||
    page === "compliance" ||
    page === "workflow-activity"
  );
}

function initialsOf(name: string | undefined): string {
  if (!name) return "CW";
  const parts = name.trim().split(/\s+/);
  return parts
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
}

export default function Workspace({
  auth,
  onAuthChanged = () => undefined,
}: WorkspaceProps) {
  const [companies, setCompanies] = useState<Company[]>([]);
  const [selectedCompanyId, setSelectedCompanyId] = useState("");
  const [companyName, setCompanyName] = useState("");
  const [industry, setIndustry] = useState("");
  const [website, setWebsite] = useState("");
  const [registrationNumber, setRegistrationNumber] = useState("");
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isCreateDialogOpen, setIsCreateDialogOpen] = useState(false);
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const [isCompanySwitcherOpen, setIsCompanySwitcherOpen] = useState(false);
  const [isAgentDrawerOpen, setIsAgentDrawerOpen] = useState(false);
  const [isTeamDialogOpen, setIsTeamDialogOpen] = useState(false);
  const [isAccountMenuOpen, setIsAccountMenuOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [success, setSuccess] = useState("");
  const [activePage, setActivePage] = useState<WorkspacePage>("dashboard");
  const [tenderToOpenId, setTenderToOpenId] = useState<string | null>(null);
  const [tenderInitialStep, setTenderInitialStep] = useState(1);
  const [activityCounts, setActivityCounts] = useState({ paused: 0, failed: 0, active: 0 });
  const [activeModel, setActiveModel] = useState("qwen2.5:3b");
  const [availableModels, setAvailableModels] = useState<string[]>([]);

  useEffect(() => {
    let mounted = true;
    listSystemModels()
      .then((res) => {
        if (mounted && res) {
          setActiveModel(res.active_model ?? "qwen2.5:3b");
          setAvailableModels(Array.isArray(res.available_models) ? res.available_models : []);
        }
      })
      .catch(() => {
        // Ignore if running in mocked test or before login
      });
    return () => {
      mounted = false;
    };
  }, []);

  async function loadCompanies() {
    setLoadState("loading");
    setLoadError("");
    try {
      const loaded = await listCompanies();
      const safeCompanies = Array.isArray(loaded) ? loaded : [];
      setCompanies(safeCompanies);
      setSelectedCompanyId((current) =>
        safeCompanies.some((company) => company.id === current)
          ? current
          : (safeCompanies.find((company) => company.id === auth?.memberships[0]?.company_id)?.id ??
            safeCompanies[0]?.id ??
            ""),
      );
      setLoadState("ready");
    } catch (reason) {
      setLoadState("error");
      setLoadError(reason instanceof Error ? reason.message : "Could not load companies.");
    }
  }

  useEffect(() => {
    void loadCompanies();
  }, [auth?.memberships]);

  async function handleSignOut() {
    try {
      await logout();
    } catch {
      // Local sign out still clears the session.
    }
    clearAuthToken();
    onAuthChanged(null);
  }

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
      setSuccess(`${company.name} workspace created.`);
      try {
        onAuthChanged(await getMe());
      } catch {
        // Membership is still enforced by the API.
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not register the company.");
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleSaveCompany(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedCompany) return;
    setIsSubmitting(true);
    setError("");
    setSuccess("");
    try {
      const updated = await updateCompany(selectedCompany.id, {
        name: companyName.trim(),
        industry: industry.trim() || undefined,
        website: website.trim() || undefined,
        registration_number: registrationNumber.trim() || undefined,
      });
      setCompanies((all) =>
        all.map((company) => (company.id === updated.id ? updated : company)),
      );
      setSuccess("Company profile saved.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save company profile.");
    } finally {
      setIsSubmitting(false);
    }
  }

  const selectedCompany = companies.find((company) => company.id === selectedCompanyId);
  const hasCompany = loadState === "ready" && companies.length > 0;
  const isRegistrationScreen = loadState === "ready" && companies.length === 0;
  const selectedRole =
    auth?.memberships.find((membership) => membership.company_id === selectedCompanyId)?.role ??
    "admin";

  if (!hasCompany) {
    return (
      <div className="cw-auth-shell">
        <header className="cw-auth-topbar">
          <ClauseWiseLogo size={32} />
          <div className="cw-onboarding-header-actions">
            <span className="cw-pill cw-pill-neutral">
              <span className="cw-dot-accent" aria-hidden="true" />
              Step 2 of 2: Workspace Setup
            </span>
            <button
              type="button"
              className="button button-secondary"
              onClick={() => void handleSignOut()}
            >
              Switch account
            </button>
          </div>
        </header>

        <main className="cw-auth-main">
          {loadState === "loading" && (
            <p role="status" className="notice">
              Loading company workspaces…
            </p>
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
            <section
              className="cw-card cw-onboarding-card"
              aria-labelledby="registration-title"
            >
              <div className="cw-onboarding-heading">
                <h1 id="registration-title">Create your company workspace</h1>
                <p>
                  Set up a dedicated workspace to store verified company credentials, review
                  tender requirements, and run deterministic compliance assessments.
                </p>
              </div>

              {auth && (
                <div className="cw-verified-profile-box">
                  <div className="cw-verified-profile-left">
                    <span className="cw-avatar-circle">{initialsOf(auth.user.full_name)}</span>
                    <div>
                      <strong>{auth.user.full_name}</strong>
                      <span>{auth.user.email}</span>
                    </div>
                  </div>
                  <span className="cw-pill cw-pill-success">
                    <span className="material-symbols-outlined cw-icon-14" aria-hidden="true">
                      verified
                    </span>
                    Verified
                  </span>
                </div>
              )}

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
      </div>
    );
  }

  const totalPendingAlerts =
    activityCounts.paused + activityCounts.failed + activityCounts.active;

  return (
    <div className="cw-enterprise-shell">
      {/* Persistent Left Sidebar (256px / 72px collapsible) */}
      <aside
        className={`cw-sidebar${isSidebarCollapsed ? " is-collapsed" : ""}`}
        aria-label="Primary Sidebar"
      >
        <div className="cw-sidebar-top">
          <div className="cw-sidebar-brand-row">
            <button
              className="brand-button"
              type="button"
              onClick={() => setActivePage("dashboard")}
              aria-label="ClauseWise home"
            >
              <ClauseWiseLogo size={32} compact={isSidebarCollapsed} />
            </button>
          </div>

          {!isSidebarCollapsed && selectedCompany && (
            <div className="cw-company-switcher-wrap">
              <button
                type="button"
                className="cw-company-switcher-btn"
                aria-expanded={isCompanySwitcherOpen}
                onClick={() => setIsCompanySwitcherOpen((open) => !open)}
              >
                <span className="cw-company-monogram">
                  {initialsOf(selectedCompany.name)}
                </span>
                <span className="cw-company-switcher-name">{selectedCompany.name}</span>
                <span className="material-symbols-outlined cw-icon-16" aria-hidden="true">
                  unfold_more
                </span>
              </button>

              {isCompanySwitcherOpen && (
                <div className="cw-company-dropdown">
                  {companies.map((company) => (
                    <button
                      key={company.id}
                      type="button"
                      className={company.id === selectedCompanyId ? "is-selected" : ""}
                      onClick={() => {
                        setSelectedCompanyId(company.id);
                        setActivePage("dashboard");
                        setTenderToOpenId(null);
                        setIsCompanySwitcherOpen(false);
                        setSuccess("");
                      }}
                    >
                      <span>{company.name}</span>
                      {company.id === selectedCompanyId && (
                        <span className="material-symbols-outlined cw-icon-16">check</span>
                      )}
                    </button>
                  ))}
                  <button
                    type="button"
                    className="cw-company-add-btn"
                    onClick={() => {
                      setIsCompanySwitcherOpen(false);
                      setError("");
                      setCompanyName("");
                      setIndustry("");
                      setIsCreateDialogOpen(true);
                    }}
                  >
                    <span className="material-symbols-outlined cw-icon-16">add</span>
                    Register company
                  </button>
                </div>
              )}
            </div>
          )}

          <nav className="cw-sidebar-nav" aria-label="Workspace">
            <div className="cw-nav-group">
              {!isSidebarCollapsed && <span className="cw-nav-group-label">Main Workspace</span>}
              {mainNavigationItems.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={`cw-nav-item${activePage === item.id ? " is-active" : ""}`}
                  aria-current={activePage === item.id ? "page" : undefined}
                  title={item.label}
                  onClick={() => {
                    setActivePage(item.id);
                    setSuccess("");
                    setTenderToOpenId(null);
                  }}
                >
                  <span className="material-symbols-outlined cw-icon-18" aria-hidden="true">
                    {item.icon}
                  </span>
                  {!isSidebarCollapsed && <span>{item.label}</span>}
                </button>
              ))}
            </div>

            <div className="cw-nav-group">
              {!isSidebarCollapsed && (
                <span className="cw-nav-group-label">AI Intelligence</span>
              )}
              {aiNavigationItems.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={`cw-nav-item${activePage === item.id ? " is-active" : ""}`}
                  aria-current={activePage === item.id ? "page" : undefined}
                  title={item.label}
                  onClick={() => {
                    setActivePage(item.id);
                    setSuccess("");
                    setTenderToOpenId(null);
                  }}
                >
                  <span className="material-symbols-outlined cw-icon-18" aria-hidden="true">
                    {item.icon}
                  </span>
                  {!isSidebarCollapsed && <span>{item.label}</span>}
                </button>
              ))}
            </div>

            <div className="cw-nav-group">
              {!isSidebarCollapsed && <span className="cw-nav-group-label">Monitoring</span>}
              <button
                type="button"
                className={`cw-nav-item${activePage === "workflow-activity" ? " is-active" : ""}`}
                aria-current={activePage === "workflow-activity" ? "page" : undefined}
                title="Workflow Activity"
                onClick={() => {
                  setActivePage("workflow-activity");
                  setSuccess("");
                  setTenderToOpenId(null);
                }}
              >
                <span className="material-symbols-outlined cw-icon-18" aria-hidden="true">
                  timeline
                </span>
                {!isSidebarCollapsed && <span>Workflow Activity</span>}
              </button>
            </div>
          </nav>
        </div>

        <div className="cw-sidebar-bottom">
          <button
            type="button"
            className={`cw-nav-item${activePage === "company-profile" ? " is-active" : ""}`}
            onClick={() => {
              setActivePage("company-profile");
              setCompanyName(selectedCompany?.name ?? "");
              setIndustry(selectedCompany?.industry ?? "");
              setWebsite(selectedCompany?.website ?? "");
              setRegistrationNumber(selectedCompany?.registration_number ?? "");
            }}
          >
            <span className="material-symbols-outlined cw-icon-18" aria-hidden="true">
              apartment
            </span>
            {!isSidebarCollapsed && <span>Company Profile</span>}
          </button>

          <button
            type="button"
            className="cw-nav-item"
            onClick={() => setIsTeamDialogOpen(true)}
          >
            <span className="material-symbols-outlined cw-icon-18" aria-hidden="true">
              settings
            </span>
            {!isSidebarCollapsed && <span>Team &amp; Roles</span>}
          </button>

          <button
            type="button"
            className="cw-nav-item cw-nav-signout"
            onClick={() => void handleSignOut()}
          >
            <span className="material-symbols-outlined cw-icon-18" aria-hidden="true">
              logout
            </span>
            {!isSidebarCollapsed && <span>Sign Out</span>}
          </button>
        </div>
      </aside>

      {/* Main Column */}
      <div className="cw-main-column">
        {/* Sticky 64px Top Navigation */}
        <header className="cw-topbar">
          <div className="cw-topbar-left">
            <button
              type="button"
              aria-label="Toggle sidebar"
              className="cw-icon-btn"
              onClick={() => setIsSidebarCollapsed((v) => !v)}
            >
              <span className="material-symbols-outlined cw-icon-18" aria-hidden="true">
                dock_to_right
              </span>
            </button>
            {selectedCompany && (
              <nav aria-label="Breadcrumb" className="cw-breadcrumb">
                <span className="cw-breadcrumb-company">{selectedCompany.name}</span>
                <span className="material-symbols-outlined cw-icon-16" aria-hidden="true">
                  chevron_right
                </span>
                <span className="cw-breadcrumb-page">{pageTitles[activePage]}</span>
              </nav>
            )}
          </div>

          <div className="cw-topbar-right">
            <div className="cw-search-box">
              <span className="material-symbols-outlined cw-icon-18" aria-hidden="true">
                search
              </span>
              <input
                type="search"
                value={searchQuery}
                onChange={(event) => setSearchQuery(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && searchQuery.trim()) {
                    setActivePage("tenders");
                  }
                }}
                placeholder="Search tenders, clauses..."
                aria-label="Search tenders and clauses"
              />
            </div>

            {availableModels.length > 0 && (
              <label className="cw-model-picker" title="Active local Ollama model">
                <span className="material-symbols-outlined cw-icon-16" aria-hidden="true">
                  smart_toy
                </span>
                <select
                  aria-label="Local AI model"
                  value={activeModel}
                  onChange={(event) => {
                    const nextModel = event.target.value;
                    setActiveModel(nextModel);
                    void setActiveSystemModel(nextModel)
                      .then((res) => {
                        setActiveModel(res.active_model);
                        setAvailableModels(res.available_models);
                        setSuccess(`Switched local AI model to ${res.active_model}.`);
                      })
                      .catch((reason: unknown) => {
                        setError(
                          reason instanceof Error
                            ? reason.message
                            : "Could not switch local AI model.",
                        );
                      });
                  }}
                >
                  {availableModels.map((modelName) => (
                    <option key={modelName} value={modelName}>
                      {modelName}
                    </option>
                  ))}
                </select>
              </label>
            )}

            <button
              type="button"
              aria-label="Agent Activity"
              title="Agent Activity"
              className="cw-icon-btn cw-notif-btn"
              onClick={() => setIsAgentDrawerOpen(true)}
            >
              <span className="material-symbols-outlined cw-icon-20" aria-hidden="true">
                notifications
              </span>
              {totalPendingAlerts > 0 && <span className="cw-notif-dot" aria-hidden="true" />}
            </button>

            <div className="account-menu-wrap">
              <button
                className="cw-user-trigger"
                type="button"
                aria-expanded={isAccountMenuOpen}
                onClick={() => setIsAccountMenuOpen((value) => !value)}
              >
                <span className="cw-avatar-circle cw-avatar-sm">
                  {initialsOf(auth?.user.full_name)}
                </span>
                <span className="material-symbols-outlined cw-icon-16" aria-hidden="true">
                  expand_more
                </span>
              </button>

              {isAccountMenuOpen && (
                <div className="account-menu">
                  <div className="cw-account-menu-header">
                    <strong>{auth?.user.full_name || "Workspace User"}</strong>
                    <span>{auth?.user.email}</span>
                    <small>
                      {selectedCompany?.name} · {selectedRole}
                    </small>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setIsAccountMenuOpen(false);
                      setActivePage("company-profile");
                      setCompanyName(selectedCompany?.name ?? "");
                      setIndustry(selectedCompany?.industry ?? "");
                      setWebsite(selectedCompany?.website ?? "");
                      setRegistrationNumber(selectedCompany?.registration_number ?? "");
                    }}
                  >
                    Company profile &amp; settings
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setIsAccountMenuOpen(false);
                      setIsTeamDialogOpen(true);
                    }}
                  >
                    Team &amp; Security
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setIsAccountMenuOpen(false);
                      setError("");
                      setCompanyName("");
                      setIndustry("");
                      setIsCreateDialogOpen(true);
                    }}
                  >
                    Register another company
                  </button>
                  <button
                    type="button"
                    className="cw-account-signout"
                    onClick={() => void handleSignOut()}
                  >
                    Sign out
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        {/* Main Content */}
        <main className="cw-main-content">
          {success && (
            <p className="form-message form-success" role="status">
              {success}
            </p>
          )}
          {activePage === "dashboard" && selectedCompany && (
            <CompanyDashboard
              companyId={selectedCompanyId}
              company={selectedCompany}
              userName={auth?.user.full_name}
              onNavigate={(destination) => {
                if (destination === "corrigendum") {
                  setTenderInitialStep(2);
                  setActivePage("corrigendum");
                } else {
                  setTenderInitialStep(1);
                  setActivePage(destination);
                }
              }}
              onOpenTender={(tenderId) => {
                setTenderToOpenId(tenderId);
                setTenderInitialStep(1);
                setActivePage("tenders");
              }}
              onOpenAgentActivity={() => setIsAgentDrawerOpen(true)}
            />
          )}
          {activePage === "project-flow" && selectedCompany && (
            <ProjectFlowPage
              companyName={selectedCompany.name}
              onNavigate={(destination) => setActivePage(destination)}
            />
          )}
          {activePage === "evidence" && (
            <CompanyEvidenceWorkspace companyId={selectedCompanyId} />
          )}
          {activePage === "tenders" && (
            <TenderWorkspace
              companyId={selectedCompanyId}
              initialTenderId={tenderToOpenId}
              initialStep={tenderInitialStep}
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
              onNavigate={(dest) => setActivePage(dest)}
              onOpenTender={(tenderId) => {
                setTenderToOpenId(tenderId);
                setActivePage("tenders");
              }}
            />
          )}
          {activePage === "company-profile" && selectedCompany && (
            <section
              className="cw-card cw-profile-card"
              aria-labelledby="company-profile-title"
            >
              <p className="eyebrow">Workspace settings</p>
              <h1 id="company-profile-title">Company Profile</h1>
              <p className="lede">
                Keep your legal entity details current for your verified evidence workspace.
              </p>
              <form className="cw-form" onSubmit={(event) => void handleSaveCompany(event)}>
                {selectedRole !== "admin" && (
                  <p className="notice" role="note">
                    Admin access is required to edit company details.
                  </p>
                )}
                <div className="cw-field">
                  <label htmlFor="profile-company-name">Company name</label>
                  <input
                    id="profile-company-name"
                    value={companyName}
                    onChange={(event) => setCompanyName(event.target.value)}
                    required
                    maxLength={200}
                    disabled={selectedRole !== "admin"}
                  />
                </div>
                <div className="cw-field">
                  <label htmlFor="profile-industry">
                    Industry <span className="cw-muted-tag">(optional)</span>
                  </label>
                  <input
                    id="profile-industry"
                    value={industry}
                    onChange={(event) => setIndustry(event.target.value)}
                    maxLength={120}
                    disabled={selectedRole !== "admin"}
                  />
                </div>
                <div className="cw-field">
                  <label htmlFor="profile-registration">
                    Registration number <span className="cw-muted-tag">(optional)</span>
                  </label>
                  <input
                    id="profile-registration"
                    value={registrationNumber}
                    onChange={(event) => setRegistrationNumber(event.target.value)}
                    maxLength={120}
                    disabled={selectedRole !== "admin"}
                  />
                </div>
                <div className="cw-field">
                  <label htmlFor="profile-website">
                    Website <span className="cw-muted-tag">(optional)</span>
                  </label>
                  <input
                    id="profile-website"
                    type="url"
                    value={website}
                    onChange={(event) => setWebsite(event.target.value)}
                    placeholder="https://example.in"
                    disabled={selectedRole !== "admin"}
                  />
                </div>
                {error && (
                  <p className="form-message form-error" role="alert">
                    {error}
                  </p>
                )}
                {selectedRole === "admin" && (
                  <button
                    className="button button-primary"
                    type="submit"
                    disabled={isSubmitting || !companyName.trim()}
                  >
                    {isSubmitting ? "Saving…" : "Save profile"}
                  </button>
                )}
              </form>
            </section>
          )}
        </main>
      </div>

      {selectedCompany && (
        <AgentActivityDrawer
          companyId={selectedCompanyId}
          isOpen={isAgentDrawerOpen}
          onClose={() => setIsAgentDrawerOpen(false)}
          onCountsChange={setActivityCounts}
          onOpenTender={(id) => {
            setTenderToOpenId(id);
            setActivePage("tenders");
          }}
        />
      )}

      {selectedCompany && isTeamDialogOpen && (
        <TeamDialog
          companyId={selectedCompanyId}
          companyName={selectedCompany.name}
          currentRole={selectedRole}
          onClose={() => setIsTeamDialogOpen(false)}
        />
      )}

      {isCreateDialogOpen && (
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
    <form className="cw-form" onSubmit={onSubmit}>
      <div className="cw-field">
        <label htmlFor={`${idPrefix}-name`}>
          Company name <span aria-hidden="true">*</span>
        </label>
        <input
          id={`${idPrefix}-name`}
          name="companyName"
          value={companyName}
          onChange={(event) => onCompanyNameChange(event.target.value)}
          maxLength={200}
          placeholder="e.g. Vertex Technologies Pvt. Ltd."
          required
        />
      </div>

      <div className="cw-field">
        <label htmlFor={`${idPrefix}-industry`}>
          Industry <span className="cw-muted-tag">(optional)</span>
        </label>
        <input
          id={`${idPrefix}-industry`}
          name="industry"
          value={industry}
          onChange={(event) => onIndustryChange(event.target.value)}
          maxLength={120}
          placeholder="e.g. Infrastructure & Construction"
        />
      </div>

      {error && (
        <p className="form-message form-error" role="alert">
          {error}
        </p>
      )}

      <div className={onCancel ? "dialog-actions" : ""}>
        {onCancel && (
          <button className="button button-secondary" type="button" onClick={onCancel}>
            Cancel
          </button>
        )}
        <button
          className={`button button-primary${onCancel ? " dialog-submit" : " cw-btn-full"}`}
          type="submit"
          disabled={isSubmitting || !companyName.trim()}
        >
          {isSubmitting ? "Creating…" : submitLabel}
        </button>
      </div>
    </form>
  );
}
