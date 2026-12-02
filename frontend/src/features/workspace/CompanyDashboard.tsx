import { useEffect, useState } from "react";

import {
  listCompanyDocuments,
  listCompanyEvidence,
} from "../../api/companyEvidence";
import type { CompanyDocument, CompanyEvidence } from "../../api/companyEvidence";
import type { Company } from "../../api/companies";
import {
  listCorrigenda,
  listCorrigendumChanges,
  listTenderRequirements,
  listTenders,
} from "../../api/tenders";
import type { Tender } from "../../api/tenders";
import { listWorkflows } from "../../api/workflows";
import type { WorkflowEvent } from "../../api/workflows";

type DashboardDestination = "evidence" | "tenders" | "corrigendum";

interface CompanyDashboardProps {
  companyId: string;
  company: Pick<Company, "name" | "industry">;
  userName?: string;
  onNavigate: (destination: DashboardDestination) => void;
  onOpenTender?: (tenderId: string) => void;
  onOpenAgentActivity?: () => void;
}

interface TenderSummaryRow {
  tender: Tender;
  pendingCount: number;
  corrigendaCount: number;
  events: WorkflowEvent[];
}

interface DashboardData {
  documents: CompanyDocument[];
  evidence: CompanyEvidence[];
  tenders: Tender[];
  pendingRequirementReviews: number;
  pendingCorrigendumReviews: number;
  analyzedCorrigenda: number;
  tenderRows: TenderSummaryRow[];
}

const EMPTY_DASHBOARD: DashboardData = {
  documents: [],
  evidence: [],
  tenders: [],
  pendingRequirementReviews: 0,
  pendingCorrigendumReviews: 0,
  analyzedCorrigenda: 0,
  tenderRows: [],
};

export default function CompanyDashboard({
  companyId,
  company,
  userName = "Workspace User",
  onNavigate,
  onOpenTender,
}: CompanyDashboardProps) {
  const [data, setData] = useState<DashboardData>(EMPTY_DASHBOARD);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");
  const [reloadVersion, setReloadVersion] = useState(0);

  useEffect(() => {
    let active = true;
    setData(EMPTY_DASHBOARD);
    setIsLoading(true);
    setError("");

    async function loadDashboard() {
      try {
        const [documents, evidence, tenders] = await Promise.all([
          listCompanyDocuments(companyId),
          listCompanyEvidence(companyId),
          listTenders(companyId),
        ]);
        const tenderDetails = await Promise.all(
          tenders.map(async (tender) => {
            const [requirements, corrigenda, workflows] = await Promise.all([
              listTenderRequirements(companyId, tender.id),
              listCorrigenda(companyId, tender.id),
              listWorkflows(companyId, tender.id),
            ]);
            const analyzedCorrigenda = corrigenda.filter(
              (document) => document.extraction_status === "completed",
            );
            const changes = await Promise.all(
              analyzedCorrigenda.map((document) =>
                listCorrigendumChanges(companyId, tender.id, document.id),
              ),
            );
            const pendingReqCount = requirements.filter(
              (requirement) => requirement.review_status === "pending",
            ).length;
            const pendingCorrCount = changes
              .flat()
              .filter((change) => change.review_status === "pending").length;
            return {
              tender,
              pendingReqCount,
              pendingCorrCount,
              pendingCount: pendingReqCount + pendingCorrCount,
              corrigendaCount: analyzedCorrigenda.length,
              events: workflows.flatMap((workflow) => workflow.events),
            };
          }),
        );
        if (!active) return;
        setData({
          documents,
          evidence,
          tenders,
          pendingRequirementReviews: tenderDetails.reduce(
            (count, detail) => count + detail.pendingReqCount,
            0,
          ),
          pendingCorrigendumReviews: tenderDetails.reduce(
            (count, detail) => count + detail.pendingCorrCount,
            0,
          ),
          analyzedCorrigenda: tenderDetails.reduce(
            (count, detail) => count + detail.corrigendaCount,
            0,
          ),
          tenderRows: tenderDetails.map((d) => ({
            tender: d.tender,
            pendingCount: d.pendingCount,
            corrigendaCount: d.corrigendaCount,
            events: d.events,
          })),
        });
      } catch (reason) {
        if (!active) return;
        setError(
          reason instanceof Error ? reason.message : "Could not load company dashboard data.",
        );
      } finally {
        if (active) setIsLoading(false);
      }
    }

    void loadDashboard();
    return () => {
      active = false;
    };
  }, [companyId, reloadVersion]);

  const approvedEvidenceCount = data.evidence.filter(
    (item) => item.review_status === "approved",
  ).length;
  const pendingEvidenceCount = data.evidence.filter(
    (item) => item.review_status === "pending",
  ).length;
  const totalPendingReviews =
    pendingEvidenceCount + data.pendingRequirementReviews + data.pendingCorrigendumReviews;
  const firstName = userName.trim().split(/\s+/)[0] || "there";

  return (
    <section className="cw-dashboard" aria-labelledby="dashboard-title">
      {/* Page Header matching Stitch 3._main_dashboard */}
      <header className="cw-page-header">
        <div>
          <h1 id="dashboard-title">Welcome back, {firstName}</h1>
          <p className="cw-page-subtitle">
            {company.name} · Tender compliance and evidence overview.
          </p>
        </div>
        <div className="cw-header-btn-group">
          <button
            type="button"
            className="button button-secondary"
            onClick={() => onNavigate("evidence")}
          >
            <span className="material-symbols-outlined cw-icon-18" aria-hidden="true">
              upload
            </span>
            Upload Documents
          </button>
          <button
            type="button"
            className="button button-primary"
            onClick={() => onNavigate("tenders")}
          >
            <span className="material-symbols-outlined cw-icon-18" aria-hidden="true">
              upload_file
            </span>
            Upload Tender
          </button>
        </div>
      </header>

      {error && (
        <div className="notice notice-error" role="alert">
          <span>{error}</span>
          <button
            className="button button-secondary"
            type="button"
            onClick={() => setReloadVersion((version) => version + 1)}
          >
            Try again
          </button>
        </div>
      )}

      {isLoading ? (
        <p role="status" className="notice">
          Loading dashboard…
        </p>
      ) : (
        <>
          {/* 4 Focused KPI Cards */}
          <section className="cw-kpi-grid" aria-label="Workspace overview metrics">
            <article className="cw-card cw-kpi-card">
              <div className="cw-kpi-head">
                <h2>Company Documents</h2>
                <span className="material-symbols-outlined cw-icon-20 cw-text-secondary">
                  folder_open
                </span>
              </div>
              <span className="cw-kpi-value">{data.documents.length}</span>
            </article>

            <article className="cw-card cw-kpi-card">
              <div className="cw-kpi-head">
                <h2>Verified Evidence</h2>
                <span className="material-symbols-outlined cw-icon-20 cw-text-success">
                  verified
                </span>
              </div>
              <span className="cw-kpi-value">{approvedEvidenceCount}</span>
            </article>

            <article className="cw-card cw-kpi-card">
              <div className="cw-kpi-head">
                <h2>Active Tenders</h2>
                <span className="material-symbols-outlined cw-icon-20 cw-text-accent">
                  description
                </span>
              </div>
              <span className="cw-kpi-value">{data.tenders.length}</span>
            </article>

            <article className="cw-card cw-kpi-card">
              <div className="cw-kpi-head">
                <h2>Pending Reviews</h2>
                <span className="material-symbols-outlined cw-icon-20 cw-text-warning">
                  pending_actions
                </span>
              </div>
              <span className="cw-kpi-value">{totalPendingReviews}</span>
            </article>
          </section>

          {/* Pending Human Approvals 4-Item Bar */}
          <section className="cw-card cw-approvals-bar" aria-labelledby="approvals-title">
            <div className="cw-approvals-header">
              <h2 id="approvals-title">Pending Human Approvals</h2>
              <span>Only approved items enter compliance assessments</span>
            </div>
            <div className="cw-approvals-grid">
              <button
                type="button"
                className="cw-approval-tile"
                onClick={() => onNavigate("evidence")}
              >
                <span>Company Evidence</span>
                <span className="cw-pill cw-pill-warning">{pendingEvidenceCount}</span>
              </button>

              <button
                type="button"
                className="cw-approval-tile"
                onClick={() => onNavigate("tenders")}
              >
                <span>Tender Requirements</span>
                <span className="cw-pill cw-pill-warning">{data.pendingRequirementReviews}</span>
              </button>

              <button
                type="button"
                className="cw-approval-tile"
                onClick={() => onNavigate("corrigendum")}
              >
                <span>Corrigenda</span>
                <span className="cw-pill cw-pill-accent">{data.analyzedCorrigenda}</span>
              </button>

              <button
                type="button"
                className="cw-approval-tile"
                onClick={() => onNavigate("tenders")}
              >
                <span>Pending Changes</span>
                <span className="cw-pill cw-pill-neutral">{data.pendingCorrigendumReviews}</span>
              </button>
            </div>
          </section>

          {/* Active Tenders Table */}
          <section className="cw-table-section" aria-labelledby="active-tenders-title">
            <div className="cw-section-header">
              <h2 id="active-tenders-title">Active Tenders</h2>
              <button
                type="button"
                className="cw-link-btn"
                onClick={() => onNavigate("tenders")}
              >
                View all tenders
              </button>
            </div>

            {data.tenderRows.length === 0 ? (
              <div className="cw-card cw-empty-card">
                <p className="empty-state">
                  No tenders uploaded yet. Click <strong>Upload Tender</strong> to evaluate your
                  first government tender.
                </p>
              </div>
            ) : (
              <div className="cw-card cw-table-wrap">
                <table className="cw-table">
                  <thead>
                    <tr>
                      <th>Tender Name</th>
                      <th>Reference</th>
                      <th>Authority</th>
                      <th>Status</th>
                      <th>Version</th>
                      <th className="cw-text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.tenderRows.map(({ tender, pendingCount, corrigendaCount }) => (
                      <tr key={tender.id}>
                        <td className="cw-td-title">{tender.title}</td>
                        <td className="cw-td-mono">{tender.tender_number || "—"}</td>
                        <td className="cw-td-muted">{tender.procuring_entity || "—"}</td>
                        <td>
                          {pendingCount > 0 ? (
                            <span className="cw-pill cw-pill-warning">
                              {pendingCount} Pending Review
                            </span>
                          ) : (
                            <span className="cw-pill cw-pill-success">Ready</span>
                          )}
                        </td>
                        <td className="cw-td-mono">v{corrigendaCount + 1}.0</td>
                        <td className="cw-text-right">
                          <button
                            type="button"
                            className="cw-table-action-btn"
                            onClick={() => {
                              if (onOpenTender) onOpenTender(tender.id);
                              else onNavigate("tenders");
                            }}
                          >
                            {pendingCount > 0 ? "Review" : "Open"}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </section>
  );
}
