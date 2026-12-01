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
import {
  chronologicalWorkflowEvents,
  describeWorkflowEvent,
  formatWorkflowEventTime,
  workflowEventOutcome,
} from "../tenders/workflowEvents";

type DashboardDestination = "evidence" | "tenders" | "corrigendum";

interface CompanyDashboardProps {
  companyId: string;
  company: Pick<Company, "name" | "industry">;
  onNavigate: (destination: DashboardDestination) => void;
}

interface TenderActivity {
  id: string;
  title: string;
  updatedAt: string;
  events: WorkflowEvent[];
}

interface DashboardData {
  documents: CompanyDocument[];
  evidence: CompanyEvidence[];
  tenders: Tender[];
  pendingRequirementReviews: number;
  analyzedCorrigenda: number;
  activity: TenderActivity[];
}

const EMPTY_DASHBOARD: DashboardData = {
  documents: [],
  evidence: [],
  tenders: [],
  pendingRequirementReviews: 0,
  analyzedCorrigenda: 0,
  activity: [],
};

export default function CompanyDashboard({
  companyId,
  company,
  onNavigate,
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
            return {
              tender,
              pendingRequirementReviews:
                requirements.filter((requirement) => requirement.review_status === "pending")
                  .length +
                changes.flat().filter((change) => change.review_status === "pending").length,
              analyzedCorrigendaCount: analyzedCorrigenda.length,
              events: workflows.flatMap((workflow) => workflow.events),
            };
          }),
        );
        if (!active) return;
        const activity = tenderDetails.map(({ tender, events }) => ({
          id: tender.id,
          title: tender.title,
          updatedAt: tender.updated_at,
          events: chronologicalWorkflowEvents(events).reverse(),
        }));
        setData({
          documents,
          evidence,
          tenders,
          pendingRequirementReviews: tenderDetails.reduce(
            (count, detail) => count + detail.pendingRequirementReviews,
            0,
          ),
          analyzedCorrigenda: tenderDetails.reduce(
            (count, detail) => count + detail.analyzedCorrigendaCount,
            0,
          ),
          activity,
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
  const activityEvents = data.activity.flatMap(({ id, title, events }) =>
    events.map((event) => ({ tenderId: id, tenderTitle: title, event })),
  );
  const recentEvents = activityEvents
    .sort(
      (first, second) =>
        Date.parse(second.event.created_at) - Date.parse(first.event.created_at),
    )
    .slice(0, 6);
  const recentTenders = [...data.activity]
    .sort((first, second) => Date.parse(second.updatedAt) - Date.parse(first.updatedAt))
    .slice(0, 5);

  return (
    <section className="dashboard-page" aria-labelledby="dashboard-title">
      <header className="dashboard-heading">
        <div>
          <p className="eyebrow">Company workspace</p>
          <h1 id="dashboard-title">Dashboard</h1>
          <p className="lede">A current view of company evidence, tenders and reviews.</p>
          <p className="dashboard-company-label">
            <strong>{company.name}</strong>
            <span>{company.industry || "Industry not specified"}</span>
          </p>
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
        <p role="status" className="notice">Loading dashboard…</p>
      ) : error ? (
        <p className="empty-state">Dashboard information is unavailable until the data can be loaded.</p>
      ) : (
        <>
          <section className="dashboard-metrics" aria-label="Company workspace metrics">
            <Metric label="Uploaded company documents" value={data.documents.length} />
            <Metric label="Approved company evidence" value={approvedEvidenceCount} />
            <Metric label="Pending evidence reviews" value={pendingEvidenceCount} />
            <Metric label="Company tenders" value={data.tenders.length} />
            <Metric
              label="Pending requirement reviews"
              value={data.pendingRequirementReviews}
            />
            <Metric label="Corrigenda analysed" value={data.analyzedCorrigenda} />
          </section>

          {data.documents.length === 0 && (
            <div className="dashboard-guidance" role="status">
              <div>
                <strong>Start with company evidence</strong>
                <p>Upload company documents so verified evidence can be used in tender assessments.</p>
              </div>
              <button
                className="button button-primary dashboard-guidance-action"
                type="button"
                onClick={() => onNavigate("evidence")}
              >
                Upload Company Documents
              </button>
            </div>
          )}
          {approvedEvidenceCount > 0 && data.tenders.length === 0 && (
            <div className="dashboard-guidance" role="status">
              <div>
                <strong>Company evidence is ready</strong>
                <p>Create a tender to review its requirements against approved evidence.</p>
              </div>
              <button
                className="button button-primary dashboard-guidance-action"
                type="button"
                onClick={() => onNavigate("tenders")}
              >
                Analyse a New Tender
              </button>
            </div>
          )}

          <section className="dashboard-section" aria-labelledby="quick-actions-title">
            <div className="dashboard-section-heading">
              <h2 id="quick-actions-title">Quick actions</h2>
            </div>
            <div className="dashboard-quick-actions">
              <button type="button" onClick={() => onNavigate("evidence")}>
                <strong>Upload Company Documents</strong>
                <span>Extract and review company evidence.</span>
              </button>
              <button type="button" onClick={() => onNavigate("tenders")}>
                <strong>Analyse a New Tender</strong>
                <span>Upload a tender and review sourced requirements.</span>
              </button>
              <button type="button" onClick={() => onNavigate("corrigendum")}>
                <strong>Analyse a Corrigendum</strong>
                <span>Select a tender to review amendments and versions.</span>
              </button>
            </div>
          </section>

          <section className="dashboard-section" aria-labelledby="recent-activity-title">
            <div className="dashboard-section-heading">
              <h2 id="recent-activity-title">Recent activity</h2>
            </div>
            {recentEvents.length > 0 ? (
              <ol className="dashboard-activity-list">
                {recentEvents.map(({ tenderId, tenderTitle, event }) => {
                  const outcome = workflowEventOutcome(event);
                  const statusClass = outcome === "success" ? "completed" : outcome;
                  return (
                    <li key={`${tenderId}-${event.id}`}>
                      <div>
                        <strong>{describeWorkflowEvent(event)}</strong>
                        <span>{tenderTitle}</span>
                      </div>
                      <div className="dashboard-activity-meta">
                        <span className={`review-status review-status-${statusClass}`}>
                          {outcome === "success"
                            ? "Successful"
                            : outcome === "failed"
                              ? "Failed"
                              : "Pending"}
                        </span>
                        <time dateTime={event.created_at}>
                          {formatWorkflowEventTime(event.created_at)}
                        </time>
                      </div>
                    </li>
                  );
                })}
              </ol>
            ) : recentTenders.length > 0 ? (
              <ol className="dashboard-activity-list">
                {recentTenders.map((tender) => (
                  <li key={tender.id}>
                    <div>
                      <strong>{tender.title}</strong>
                      <span>Tender workspace</span>
                    </div>
                    <time dateTime={tender.updatedAt}>
                      Updated {formatWorkflowEventTime(tender.updatedAt)}
                    </time>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="empty-state">
                No workflow activity or tenders have been recorded for this company yet.
              </p>
            )}
          </section>
        </>
      )}
    </section>
  );
}

function Metric({ label, value }: { label: string; value: number }) {
  return (
    <article className="dashboard-metric">
      <span>{label}</span>
      <strong>{value}</strong>
    </article>
  );
}
