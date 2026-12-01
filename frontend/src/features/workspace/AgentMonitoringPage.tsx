import { useEffect, useMemo, useState } from "react";

import { listCompanyDocuments } from "../../api/companyEvidence";
import type { CompanyDocument } from "../../api/companyEvidence";
import { listTenders } from "../../api/tenders";
import type { Tender } from "../../api/tenders";
import { listWorkflows } from "../../api/workflows";
import type { WorkflowEvent, WorkflowRun } from "../../api/workflows";
import ComplianceWorkspace from "../tenders/ComplianceWorkspace";
import {
  chronologicalWorkflowEvents,
  describeWorkflowEvent,
  formatWorkflowEventTime,
  WORKFLOW_STAGE_LABELS,
  workflowEventOutcome,
} from "../tenders/workflowEvents";

export type AgentId = "company-evidence" | "tender-analysis" | "corrigendum-analysis" | "compliance";
export type MonitoringPage = AgentId | "workflow-activity";

type ModuleDestination = "evidence" | "tenders" | "corrigendum";

interface AgentMonitoringPageProps {
  companyId: string;
  page: MonitoringPage;
  onNavigate: (destination: ModuleDestination) => void;
  onOpenTender?: (tenderId: string) => void;
}

interface WorkflowRecord {
  tender: Tender;
  workflow: WorkflowRun;
}

interface AgentDescriptor {
  id: AgentId;
  name: string;
  responsibility: string;
  inputs: string[];
  destination: ModuleDestination | "compliance";
  actionLabel: string;
}

const AGENTS: Record<AgentId, AgentDescriptor> = {
  "company-evidence": {
    id: "company-evidence",
    name: "Company Evidence Agent",
    responsibility:
      "Extracts candidate company evidence from uploaded PDFs and retains source references for human review.",
    inputs: [
      "Uploaded company PDF documents",
      "Extracted evidence candidates and cited source pages",
      "Human review decisions before evidence is treated as verified",
    ],
    destination: "evidence",
    actionLabel: "Open Company Evidence",
  },
  "tender-analysis": {
    id: "tender-analysis",
    name: "Tender Analysis Agent",
    responsibility:
      "Extracts requirement candidates from original tender documents for source-based human review.",
    inputs: [
      "Original tender PDF documents",
      "Requirement wording, category, and cited source page",
      "Human approval decisions for the verified requirement baseline",
    ],
    destination: "tenders",
    actionLabel: "Open Company Tenders",
  },
  "corrigendum-analysis": {
    id: "corrigendum-analysis",
    name: "Corrigendum Analysis Agent",
    responsibility:
      "Compares corrigenda with the approved tender baseline and proposes source-validated requirement changes.",
    inputs: [
      "Approved tender requirement versions",
      "Uploaded corrigendum or revised tender PDFs",
      "Added, modified, or deleted wording and its source references",
    ],
    destination: "corrigendum",
    actionLabel: "Open Corrigendum Analysis",
  },
  compliance: {
    id: "compliance",
    name: "Compliance Assessment Engine",
    responsibility:
      "Compares approved tender requirements with approved company evidence and records outcomes with explanations and sources.",
    inputs: [
      "Approved latest tender requirement versions",
      "Verified company evidence selected for the workflow",
      "Assessment outcomes, explanations, and cited source references",
    ],
    destination: "compliance",
    actionLabel: "Open Compliance Assessment",
  },
};

const WORKFLOW_STATUS_LABELS: Record<WorkflowRun["status"], string> = {
  queued: "Queued",
  running: "In progress",
  waiting_for_review: "Waiting for human review",
  waiting_for_job: "Waiting for document processing",
  failed: "Failed",
  completed: "Completed",
};

const REVIEW_STAGE_LABELS: Record<string, string> = {
  requirement_review: "Original requirement review",
  original_review: "Original requirement review",
  corrigendum_review: "Corrigendum change review",
  evidence_review: "Company evidence review",
  confirm_no_changes: "Corrigendum no-change confirmation",
};

function agentForStage(stage: string | null): AgentId | null {
  if (!stage) return null;
  if (/^evidence_\d+_extraction$/.test(stage)) return "company-evidence";
  if (stage === "original_analysis") return "tender-analysis";
  if (/^corrigendum_\d+_analysis$/.test(stage)) return "corrigendum-analysis";
  if (stage === "source_validation" || stage === "compliance_assessment") {
    return "compliance";
  }
  return null;
}

function isHumanReviewStage(stage: string | null): boolean {
  return stage !== null && Object.hasOwn(REVIEW_STAGE_LABELS, stage);
}

function isRelatedToAgent(stage: string | null, agentId: AgentId): boolean {
  if (agentForStage(stage) === agentId) return true;
  if (agentId === "company-evidence") return stage === "evidence_review";
  if (agentId === "tender-analysis") {
    return stage === "original_review" || stage === "requirement_review";
  }
  if (agentId === "corrigendum-analysis") {
    return stage === "corrigendum_review" || stage === "confirm_no_changes";
  }
  return stage === "compliance_assessment";
}

function stageLabel(stage: string | null): string {
  if (!stage) return "Workflow stage not recorded";
  return (
    WORKFLOW_STAGE_LABELS[stage] ??
    REVIEW_STAGE_LABELS[stage] ??
    stage.replaceAll("_", " ")
  );
}

function statusClass(status: WorkflowRun["status"]): string {
  if (status === "completed") return "completed";
  if (status === "failed") return "failed";
  return "pending";
}

function eventResponsibleParty(event: WorkflowEvent): string {
  const agentId = agentForStage(event.stage);
  if (agentId) return AGENTS[agentId].name;
  if (isHumanReviewStage(event.stage)) return "Human review";
  if (event.event_type.startsWith("workflow_")) return "Workflow orchestration";
  return "Processing stage not attributed";
}

export default function AgentMonitoringPage({
  companyId,
  page,
  onNavigate,
  onOpenTender,
}: AgentMonitoringPageProps) {
  const [records, setRecords] = useState<WorkflowRecord[]>([]);
  const [companyDocuments, setCompanyDocuments] = useState<CompanyDocument[]>([]);
  const [tenders, setTenders] = useState<Tender[]>([]);
  const [selectedTenderId, setSelectedTenderId] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setRecords([]);
    setCompanyDocuments([]);
    setTenders([]);
    setSelectedTenderId("");
    setIsLoading(true);
    setError("");

    async function loadMonitoringData() {
      try {
        const [loadedTenders, loadedDocuments] = await Promise.all([
          listTenders(companyId),
          page === "company-evidence"
            ? listCompanyDocuments(companyId)
            : Promise.resolve([] as CompanyDocument[]),
        ]);
        const loadedWorkflows = await Promise.all(
          loadedTenders.map(async (tender) => ({
            tender,
            workflows: await listWorkflows(companyId, tender.id),
          })),
        );
        if (!active) return;
        setTenders(loadedTenders);
        setCompanyDocuments(loadedDocuments);
        setSelectedTenderId((current) =>
          loadedTenders.some((tender) => tender.id === current)
            ? current
            : (loadedTenders[0]?.id ?? ""),
        );
        setRecords(
          loadedWorkflows.flatMap(({ tender, workflows }) =>
            workflows.map((workflow) => ({ tender, workflow })),
          ),
        );
      } catch (reason) {
        if (!active) return;
        setError(
          reason instanceof Error ? reason.message : "Could not load workflow monitoring data.",
        );
      } finally {
        if (active) setIsLoading(false);
      }
    }

    void loadMonitoringData();
    return () => {
      active = false;
    };
  }, [companyId, page]);

  const sortedRecords = useMemo(
    () =>
      [...records].sort(
        (first, second) =>
          Date.parse(second.workflow.created_at) - Date.parse(first.workflow.created_at),
      ),
    [records],
  );

  if (page === "workflow-activity") {
    return (
      <WorkflowActivityView
        records={sortedRecords}
        isLoading={isLoading}
        error={error}
      />
    );
  }

  const descriptor = AGENTS[page];
  const relatedRecords = sortedRecords.filter((record) =>
    isRelatedToAgent(record.workflow.current_stage, descriptor.id) ||
    record.workflow.events.some((event) => isRelatedToAgent(event.stage, descriptor.id)),
  );
  const currentRecords = sortedRecords.filter(
    (record) =>
      (agentForStage(record.workflow.current_stage) === descriptor.id ||
        (record.workflow.status === "waiting_for_review" &&
          isRelatedToAgent(record.workflow.current_stage, descriptor.id))) &&
      record.workflow.status !== "completed",
  );
  const relatedEvents = relatedRecords.flatMap(({ tender, workflow }) =>
    workflow.events
      .filter((event) => isRelatedToAgent(event.stage, descriptor.id))
      .map((event) => ({ event, tenderTitle: tender.title, workflow })),
  );
  const recentEvents = relatedEvents
    .sort(
      (first, second) =>
        Date.parse(second.event.created_at) - Date.parse(first.event.created_at),
    )
    .slice(0, 6);

  return (
    <section className="agent-detail-page" aria-labelledby="agent-detail-title">
      <header className="agent-detail-heading">
        <div>
          <p className="eyebrow">AI agents</p>
          <h1 id="agent-detail-title">{descriptor.name}</h1>
          <p className="lede">{descriptor.responsibility}</p>
        </div>
        <button
          className="button button-secondary agent-module-link"
          type="button"
          onClick={() =>
            descriptor.destination === "compliance"
              ? onNavigate("tenders")
              : onNavigate(descriptor.destination)
          }
        >
          {descriptor.actionLabel}
        </button>
      </header>

      <section className="agent-info-grid" aria-label={`${descriptor.name} details`}>
        <article className="agent-info-panel">
          <h2>Responsibility</h2>
          <p>{descriptor.responsibility}</p>
        </article>
        <article className="agent-info-panel">
          <h2>Documents and data processed</h2>
          <ul>
            {descriptor.inputs.map((input) => <li key={input}>{input}</li>)}
          </ul>
        </article>
      </section>

      <section className="agent-status-section" aria-labelledby="agent-status-title">
        <div className="monitoring-section-heading">
          <h2 id="agent-status-title">Current status</h2>
          <p>Status is shown only when existing records report a relevant process.</p>
        </div>
        {isLoading ? (
          <p role="status" className="notice">Loading recorded workflow status…</p>
        ) : error ? (
          <p className="form-message form-error" role="alert">{error}</p>
        ) : descriptor.id === "company-evidence" ? (
          <CompanyDocumentStatus documents={companyDocuments} />
        ) : currentRecords.length > 0 ? (
          <ul className="monitoring-run-list">
            {currentRecords.map(({ tender, workflow }) => (
              <li key={workflow.id}>
                <div>
                  <strong>{tender.title}</strong>
                  <span>{stageLabel(workflow.current_stage)}</span>
                  {workflow.status === "waiting_for_review" && (
                    <span>Human review is required for this workflow stage.</span>
                  )}
                  {workflow.waiting_for && (
                    <span>Waiting for: {workflow.waiting_for.replaceAll("_", " ")}</span>
                  )}
                </div>
                <span className={`review-status review-status-${statusClass(workflow.status)}`}>
                  {WORKFLOW_STATUS_LABELS[workflow.status]}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="empty-state">
            No current workflow stage is attributed to this component by the available records.
          </p>
        )}
      </section>

      {descriptor.id === "compliance" && (
        <section className="agent-compliance-link" aria-labelledby="agent-compliance-title">
          <div className="monitoring-section-heading">
            <h2 id="agent-compliance-title">Existing compliance assessment</h2>
            <p>Select an existing tender to open its assessment and workflow controls.</p>
          </div>
          {tenders.length === 0 ? (
            <p className="empty-state">No tenders are available for this company yet.</p>
          ) : (
            <>
              <label className="field-label" htmlFor="agent-compliance-tender">
                Tender
              </label>
              <select
                id="agent-compliance-tender"
                value={selectedTenderId}
                onChange={(event) => setSelectedTenderId(event.target.value)}
              >
                {tenders.map((tender) => (
                  <option key={tender.id} value={tender.id}>{tender.title}</option>
                ))}
              </select>
              {selectedTenderId && (
                <ComplianceWorkspace
                  companyId={companyId}
                  tenderId={selectedTenderId}
                  onNavigateToTenderUpload={
                    onOpenTender ? () => onOpenTender(selectedTenderId) : undefined
                  }
                />
              )}
            </>
          )}
        </section>
      )}

      <section className="agent-activity-section" aria-labelledby="agent-activity-title">
        <div className="monitoring-section-heading">
          <h2 id="agent-activity-title">Recent related workflow activity</h2>
          <p>Only existing events associated with this agent’s recorded stages are shown.</p>
        </div>
        {isLoading ? (
          <p role="status" className="notice">Loading workflow activity…</p>
        ) : error ? (
          <p className="form-message form-error" role="alert">{error}</p>
        ) : recentEvents.length === 0 ? (
          <p className="empty-state">No related workflow events have been recorded.</p>
        ) : (
          <ActivityEventList
            items={recentEvents}
            showTender
          />
        )}
      </section>
    </section>
  );
}

function CompanyDocumentStatus({ documents }: { documents: CompanyDocument[] }) {
  const processing = documents.filter(
    (document) =>
      document.extraction_status === "pending" ||
      document.extraction_status === "processing",
  ).length;
  const failed = documents.filter((document) => document.extraction_status === "failed").length;
  const completed = documents.filter(
    (document) =>
      document.extraction_status === "completed" ||
      document.extraction_status === "needs_ocr",
  ).length;
  return (
    <div className="agent-document-status" aria-label="Company document processing status">
      <p>
        Document processing status (from company document records; not an agent execution claim):
      </p>
      <span>Processing <strong>{processing}</strong></span>
      <span>Completed or OCR required <strong>{completed}</strong></span>
      <span>Failed <strong>{failed}</strong></span>
      {documents.length === 0 && (
        <p className="empty-state">No company documents have been uploaded.</p>
      )}
    </div>
  );
}

interface ActivityListItem {
  event: WorkflowEvent;
  tenderTitle: string;
  workflow: WorkflowRun;
}

function ActivityEventList({
  items,
  showTender,
}: {
  items: ActivityListItem[];
  showTender: boolean;
}) {
  return (
    <ol className="monitoring-event-list" aria-label="Recorded workflow events">
      {items.map(({ event, tenderTitle, workflow }) => {
        const outcome = workflowEventOutcome(event);
        const outcomeClass = outcome === "success" ? "completed" : outcome;
        return (
          <li key={`${workflow.id}-${event.id}`}>
            <div className="monitoring-event-main">
              <strong>{describeWorkflowEvent(event)}</strong>
              <span>
                Stage: {stageLabel(event.stage)} · Responsible: {eventResponsibleParty(event)}
              </span>
              {showTender && <span>Tender: {tenderTitle}</span>}
            </div>
            <div className="monitoring-event-meta">
              <span className={`review-status review-status-${outcomeClass}`}>
                {outcome === "success" ? "Successful" : outcome === "failed" ? "Failed" : "Pending"}
              </span>
              <time dateTime={event.created_at}>{formatWorkflowEventTime(event.created_at)}</time>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function WorkflowActivityView({
  records,
  isLoading,
  error,
}: {
  records: WorkflowRecord[];
  isLoading: boolean;
  error: string;
}) {
  const chronologicalRuns = [...records].sort(
    (first, second) =>
      Date.parse(second.workflow.updated_at) - Date.parse(first.workflow.updated_at),
  );
  const eventItems = chronologicalRuns.flatMap(({ tender, workflow }) =>
    chronologicalWorkflowEvents(workflow.events)
      .map((event) => ({ event, tenderTitle: tender.title, workflow })),
  ).sort(
    (first, second) =>
      Date.parse(first.event.created_at) - Date.parse(second.event.created_at) ||
      first.event.id.localeCompare(second.event.id),
  );

  return (
    <section className="workflow-monitoring-page" aria-labelledby="workflow-monitoring-title">
      <header className="agent-detail-heading">
        <div>
          <p className="eyebrow">LangGraph orchestration</p>
          <h1 id="workflow-monitoring-title">Workflow Activity</h1>
          <p className="lede">
            Recorded stages, agent attribution, human review waits, and outcomes for this company.
          </p>
        </div>
      </header>

      {error && <p className="form-message form-error" role="alert">{error}</p>}
      {isLoading ? (
        <p role="status" className="notice">Loading workflow records…</p>
      ) : records.length === 0 ? (
        <p className="empty-state">
          No workflow runs have been recorded for this company.
        </p>
      ) : (
        <>
          <section className="workflow-run-section" aria-labelledby="workflow-runs-title">
            <div className="monitoring-section-heading">
              <h2 id="workflow-runs-title">Workflow runs</h2>
              <p>Current stage and status are taken directly from each workflow record.</p>
            </div>
            <ul className="monitoring-run-list">
              {chronologicalRuns.map(({ tender, workflow }) => {
                const stageAgent = agentForStage(workflow.current_stage);
                const waitingForHuman = workflow.status === "waiting_for_review";
                return (
                  <li key={workflow.id}>
                    <div className="workflow-run-content">
                      <strong>{tender.title}</strong>
                      <span>Stage: {stageLabel(workflow.current_stage)}</span>
                      <span>
                        Responsible:{" "}
                        {stageAgent
                          ? AGENTS[stageAgent].name
                          : waitingForHuman || isHumanReviewStage(workflow.current_stage)
                            ? "Human review"
                            : "Workflow orchestration"}
                      </span>
                      {waitingForHuman && (
                        <span className="workflow-human-review">
                          Human review required
                          {workflow.waiting_for
                            ? `: ${workflow.waiting_for.replaceAll("_", " ")}`
                            : ""}
                        </span>
                      )}
                      {workflow.status === "failed" && workflow.error_message && (
                        <span className="workflow-failure-message">{workflow.error_message}</span>
                      )}
                    </div>
                    <span className={`review-status review-status-${statusClass(workflow.status)}`}>
                      {WORKFLOW_STATUS_LABELS[workflow.status]}
                    </span>
                  </li>
                );
              })}
            </ul>
          </section>

          <section className="workflow-monitoring-events" aria-labelledby="workflow-events-title">
            <div className="monitoring-section-heading">
              <h2 id="workflow-events-title">Recorded event history</h2>
              <p>Each event is labeled only with the agent or stage identified by its record.</p>
            </div>
            {eventItems.length === 0 ? (
              <p className="empty-state">These workflow runs have no recorded events.</p>
            ) : (
              <ActivityEventList items={eventItems} showTender />
            )}
          </section>
        </>
      )}
    </section>
  );
}
