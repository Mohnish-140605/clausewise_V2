import { useEffect, useState } from "react";

import {
  createComplianceAssessment,
  downloadComplianceExport,
  getComplianceAssessment,
  listComplianceAssessments,
} from "../../api/compliance";
import { listCompanyDocuments } from "../../api/companyEvidence";
import type { CompanyDocument } from "../../api/companyEvidence";
import { listTenderDocuments } from "../../api/tenders";
import type { TenderDocument } from "../../api/tenders";
import {
  getWorkflow,
  listWorkflows,
  resumeWorkflow,
  retryWorkflow,
  startWorkflow,
} from "../../api/workflows";
import type { WorkflowRun, WorkflowStatus } from "../../api/workflows";
import {
  WORKFLOW_STAGE_LABELS,
  chronologicalWorkflowEvents,
  describeWorkflowEvent,
  formatWorkflowEventTime,
  workflowEventOutcome,
} from "./workflowEvents";
import type {
  ComplianceAssessment,
  ComplianceAssessmentSummary,
  ComplianceOutcome,
} from "../../api/compliance";

const WORKFLOW_STATUS_LABELS: Record<WorkflowStatus, string> = {
  queued: "Queued",
  running: "In progress",
  waiting_for_review: "Waiting for human review",
  waiting_for_job: "Waiting for document processing",
  failed: "Failed",
  completed: "Completed",
};

interface ComplianceWorkspaceProps {
  companyId: string;
  tenderId: string;
  onNavigateToTenderUpload?: () => void;
}

const OUTCOME_LABELS: Record<ComplianceOutcome, string> = {
  compliant: "Compliant",
  partially_compliant: "Partially Compliant",
  non_compliant: "Non-Compliant",
  insufficient_evidence: "Insufficient Evidence",
  requires_review: "Requires Review",
};

export default function ComplianceWorkspace({
  companyId,
  tenderId,
  onNavigateToTenderUpload,
}: ComplianceWorkspaceProps) {
  const [assessments, setAssessments] = useState<ComplianceAssessmentSummary[]>([]);
  const [selectedAssessment, setSelectedAssessment] = useState<ComplianceAssessment | null>(null);
  const [companyDocuments, setCompanyDocuments] = useState<CompanyDocument[]>([]);
  const [tenderDocuments, setTenderDocuments] = useState<TenderDocument[] | null>(null);
  const [selectedDocumentIds, setSelectedDocumentIds] = useState<string[]>([]);
  const [workflows, setWorkflows] = useState<WorkflowRun[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isRunning, setIsRunning] = useState(false);
  const [isStartingWorkflow, setIsStartingWorkflow] = useState(false);
  const [workflowActionId, setWorkflowActionId] = useState<string | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setError("");
    setAssessments([]);
    setSelectedAssessment(null);
    setCompanyDocuments([]);
    setTenderDocuments(null);
    setSelectedDocumentIds([]);
    setWorkflows([]);
    Promise.all([
      listComplianceAssessments(companyId, tenderId),
      listCompanyDocuments(companyId),
      listWorkflows(companyId, tenderId),
      listTenderDocuments(companyId, tenderId),
    ])
      .then(([loadedAssessments, loadedDocuments, loadedWorkflows, loadedTenderDocuments]) => {
        if (active) {
          setAssessments(loadedAssessments);
          setCompanyDocuments(loadedDocuments);
          setTenderDocuments(loadedTenderDocuments);
          setSelectedDocumentIds(
            loadedDocuments
              .filter((document) => document.extraction_status !== "failed")
              .map((document) => document.id),
          );
          setWorkflows(loadedWorkflows);
        }
      })
      .catch((reason: unknown) => {
        if (active) {
          setError(reason instanceof Error ? reason.message : "Could not load assessment history.");
        }
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [companyId, tenderId]);

  const latestWorkflow = workflows[0] ?? null;
  const hasActiveWorkflow =
    latestWorkflow !== null &&
    ["queued", "running", "waiting_for_review", "waiting_for_job"].includes(
      latestWorkflow.status,
    );
  const hasOriginalTender =
    tenderDocuments?.some((document) => document.document_kind === "original") ?? false;

  useEffect(() => {
    if (!latestWorkflow || !hasActiveWorkflow) return;
    let active = true;
    const timer = window.setTimeout(() => {
      void getWorkflow(companyId, tenderId, latestWorkflow.id)
        .then((current) => {
          if (!active) return;
          setWorkflows((existing) => [
            current,
            ...existing.filter((workflow) => workflow.id !== current.id),
          ]);
          if (current.status === "completed" && current.assessment_id) {
            void Promise.all([
              listComplianceAssessments(companyId, tenderId),
              getComplianceAssessment(companyId, tenderId, current.assessment_id),
            ])
              .then(([history, assessment]) => {
                if (active) {
                  setAssessments(history);
                  setSelectedAssessment(assessment);
                }
              })
              .catch((reason: unknown) => {
                if (active) {
                  setError(
                    reason instanceof Error
                      ? reason.message
                      : "Could not load the final workflow assessment.",
                  );
                }
              });
          }
        })
        .catch((reason: unknown) => {
          if (active) {
            setError(
              reason instanceof Error ? reason.message : "Could not refresh workflow status.",
            );
          }
        });
    }, 1500);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [companyId, tenderId, latestWorkflow, hasActiveWorkflow]);

  async function handleRunAssessment() {
    setIsRunning(true);
    setError("");
    try {
      const created = await createComplianceAssessment(companyId, tenderId);
      setSelectedAssessment(created);
      setAssessments((current) => [
        created,
        ...current.filter((assessment) => assessment.id !== created.id),
      ]);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not run compliance assessment.");
    } finally {
      setIsRunning(false);
    }
  }

  async function handleSelectAssessment(assessment: ComplianceAssessmentSummary) {
    setError("");
    try {
      setSelectedAssessment(
        await getComplianceAssessment(companyId, tenderId, assessment.id),
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load assessment details.");
    }
  }

  async function handleStartWorkflow() {
    setIsStartingWorkflow(true);
    setError("");
    try {
      const created = await startWorkflow(companyId, tenderId, {
        idempotency_key: crypto.randomUUID(),
        company_document_ids: selectedDocumentIds,
      });
      setWorkflows((current) => [
        created,
        ...current.filter((workflow) => workflow.id !== created.id),
      ]);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not start the tender workflow.");
    } finally {
      setIsStartingWorkflow(false);
    }
  }

  async function handleWorkflowAction(workflow: WorkflowRun, action: "resume" | "retry") {
    setWorkflowActionId(workflow.id);
    setError("");
    try {
      const updated =
        action === "retry"
          ? await retryWorkflow(companyId, tenderId, workflow.id)
          : await resumeWorkflow(companyId, tenderId, workflow.id);
      setWorkflows((current) => [
        updated,
        ...current.filter((item) => item.id !== updated.id),
      ]);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update the workflow.");
    } finally {
      setWorkflowActionId(null);
    }
  }

  function toggleDocument(documentId: string) {
    setSelectedDocumentIds((current) =>
      current.includes(documentId)
        ? current.filter((id) => id !== documentId)
        : [...current, documentId],
    );
  }

  return (
    <section className="cw-compliance" aria-labelledby="compliance-title">
      {/* Header */}
      <header className="cw-compliance-header">
        <div className="cw-compliance-header-text">
          <span className="cw-compliance-eyebrow">Compliance Engine</span>
          <h3 id="compliance-title">Tender Compliance Assessment</h3>
          <p>
            The coordinated workflow processes tender documents, pauses for human review, and
            assesses only approved requirements and evidence.
          </p>
        </div>
        <div className="cw-compliance-header-actions">
          <button
            className="cw-btn cw-btn-primary"
            type="button"
            disabled={isRunning || isLoading || hasActiveWorkflow}
            onClick={() => void handleRunAssessment()}
          >
            {isRunning ? (
              <>
                <span className="cw-spinner" /> Assessing…
              </>
            ) : (
              <>
                <span className="material-symbols-outlined">play_arrow</span>
                Run Assessment
              </>
            )}
          </button>
        </div>
      </header>

      {error && (
        <div className="cw-alert cw-alert-error" role="alert">
          <span className="material-symbols-outlined">error</span>
          {error}
        </div>
      )}

      {/* Workflow Panel */}
      <div className="cw-workflow-card">
        <div className="cw-workflow-card-header">
          <div className="cw-workflow-card-title">
            <span className="cw-workflow-icon">
              <span className="material-symbols-outlined">account_tree</span>
            </span>
            <div>
              <h4>Tender-to-Compliance Workflow</h4>
              <p>Select company documents to process. Uploaded corrigenda are handled in sequence.</p>
            </div>
          </div>
          {latestWorkflow && (
            <span className={`cw-status-badge cw-status-${latestWorkflow.status}`}>
              {WORKFLOW_STATUS_LABELS[latestWorkflow.status]}
            </span>
          )}
        </div>

        {!isLoading && tenderDocuments && !hasOriginalTender && (
          <div className="cw-prerequisite" role="status">
            <span className="material-symbols-outlined">warning</span>
            <div>
              <strong>Original tender required</strong>
              <p>Upload an original tender PDF before starting this workflow.</p>
            </div>
            {onNavigateToTenderUpload && (
              <button
                className="cw-btn cw-btn-secondary"
                type="button"
                onClick={onNavigateToTenderUpload}
              >
                Open Tender Upload
              </button>
            )}
          </div>
        )}

        {companyDocuments.length === 0 ? (
          <div className="cw-empty-state">
            <span className="material-symbols-outlined">folder_open</span>
            <p>Upload company documents in the company workspace to include evidence.</p>
          </div>
        ) : (
          <fieldset className="cw-document-grid" disabled={hasActiveWorkflow || isLoading}>
            <legend>Company Evidence Documents</legend>
            {companyDocuments.map((document) => (
              <label
                key={document.id}
                className={`cw-document-option ${selectedDocumentIds.includes(document.id) ? "is-selected" : ""}`}
              >
                <input
                  type="checkbox"
                  checked={selectedDocumentIds.includes(document.id)}
                  onChange={() => toggleDocument(document.id)}
                />
                <div className="cw-document-option-content">
                  <span className="cw-document-name">{document.original_filename}</span>
                  <span className={`cw-status-badge cw-status-${document.extraction_status}`}>
                    {document.extraction_status.replaceAll("_", " ")}
                  </span>
                </div>
              </label>
            ))}
          </fieldset>
        )}

        <div className="cw-workflow-actions">
          <button
            className="cw-btn cw-btn-primary"
            type="button"
            disabled={isStartingWorkflow || isLoading || hasActiveWorkflow || !hasOriginalTender}
            onClick={() => void handleStartWorkflow()}
          >
            {isStartingWorkflow ? (
              <>
                <span className="cw-spinner" /> Starting…
              </>
            ) : (
              <>
                <span className="material-symbols-outlined">bolt</span>
                Start Workflow
              </>
            )}
          </button>
          {hasActiveWorkflow && (
            <span className="cw-workflow-hint">
              <span className="cw-live-dot" /> Workflow in progress
            </span>
          )}
        </div>

        {latestWorkflow && (
          <div className="cw-workflow-status" aria-live="polite">
            <div className="cw-workflow-status-header">
              <div>
                <strong>Current Stage</strong>
                <p>
                  {WORKFLOW_STAGE_LABELS[latestWorkflow.current_stage] ??
                    latestWorkflow.current_stage.replaceAll("_", " ")}
                </p>
              </div>
              {latestWorkflow.completed_stages.length > 0 && (
                <div className="cw-workflow-progress">
                  <span className="cw-progress-label">Progress</span>
                  <div className="cw-progress-bar">
                    <div
                      className="cw-progress-fill"
                      style={{
                        width: `${Math.round(
                          (latestWorkflow.completed_stages.length /
                            (latestWorkflow.completed_stages.length + 1)) * 100,
                        )}%`,
                      }}
                    />
                  </div>
                </div>
              )}
            </div>

            {latestWorkflow.waiting_for && (
              <div className="cw-waiting-banner">
                <span className="material-symbols-outlined">pause_circle</span>
                <div>
                  {latestWorkflow.waiting_for === "requirement_review" && (
                    <p>Review and approve or reject extracted tender requirements in the tender workspace.</p>
                  )}
                  {latestWorkflow.waiting_for === "corrigendum_review" && (
                    <p>Review detected corrigendum changes in the corrigendum workspace.</p>
                  )}
                  {latestWorkflow.waiting_for === "confirm_no_changes" && (
                    <p>Confirm that this corrigendum contains no supported changes in the corrigendum workspace.</p>
                  )}
                  {latestWorkflow.waiting_for === "evidence_review" && (
                    <p>Review extracted company evidence in the company workspace.</p>
                  )}
                  {latestWorkflow.waiting_for === "document_processing" && (
                    <p>Document processing is running. This workflow will resume automatically when it finishes.</p>
                  )}
                </div>
              </div>
            )}

            {latestWorkflow.status === "failed" && (
              <div className="cw-alert cw-alert-error">
                <span className="material-symbols-outlined">error</span>
                <div>
                  <strong>Workflow Failed</strong>
                  <p>{latestWorkflow.error_message ?? "The workflow failed."}</p>
                </div>
                <button
                  className="cw-btn cw-btn-secondary"
                  type="button"
                  disabled={workflowActionId === latestWorkflow.id}
                  onClick={() => void handleWorkflowAction(latestWorkflow, "retry")}
                >
                  {workflowActionId === latestWorkflow.id ? "Retrying…" : "Retry"}
                </button>
              </div>
            )}

            {latestWorkflow.status === "waiting_for_review" && (
              <button
                className="cw-btn cw-btn-secondary"
                type="button"
                disabled={workflowActionId === latestWorkflow.id}
                onClick={() => void handleWorkflowAction(latestWorkflow, "resume")}
              >
                {workflowActionId === latestWorkflow.id ? "Resuming…" : "Resume After Review"}
              </button>
            )}

            {latestWorkflow.status === "completed" && latestWorkflow.assessment_id && (
              <div className="cw-success-banner">
                <span className="material-symbols-outlined">check_circle</span>
                <p>Final assessment: {latestWorkflow.assessment_id}</p>
              </div>
            )}

            {/* Event Timeline */}
            <div className="cw-event-timeline">
              <h5>Workflow Activity</h5>
              {latestWorkflow.events.length === 0 ? (
                <p className="cw-empty-state">No workflow events have been recorded yet.</p>
              ) : (
                <ol className="cw-event-list" aria-label="Workflow event history">
                  {chronologicalWorkflowEvents(latestWorkflow.events).map((event) => {
                    const outcome = workflowEventOutcome(event);
                    const outcomeLabel =
                      outcome === "success"
                        ? "Successful"
                        : outcome === "failed"
                          ? "Failed"
                          : "Pending";
                    return (
                      <li
                        className={`cw-event-item cw-event-${outcome}`}
                        key={event.id}
                      >
                        <div className="cw-event-dot" />
                        <div className="cw-event-content">
                          <div className="cw-event-heading">
                            <strong>{describeWorkflowEvent(event)}</strong>
                            <span className={`cw-status-badge cw-status-${outcome === "success" ? "completed" : outcome}`}>
                              {outcomeLabel}
                            </span>
                          </div>
                          <time dateTime={event.created_at}>
                            {formatWorkflowEventTime(event.created_at)}
                          </time>
                        </div>
                      </li>
                    );
                  })}
                </ol>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Assessment History */}
      <div className="cw-assessment-section">
        <div className="cw-section-header">
          <h4>Assessment History</h4>
          <span className="cw-section-count">{assessments.length} assessments</span>
        </div>
        {isLoading ? (
          <div className="cw-loading">
            <span className="cw-spinner" /> Loading assessment history…
          </div>
        ) : assessments.length === 0 ? (
          <div className="cw-empty-state">
            <span className="material-symbols-outlined">history</span>
            <p>No assessments have been run for this tender.</p>
          </div>
        ) : (
          <div className="cw-assessment-grid">
            {assessments.map((assessment) => (
              <button
                key={assessment.id}
                type="button"
                className={`cw-assessment-card ${selectedAssessment?.id === assessment.id ? "is-selected" : ""}`}
                aria-pressed={selectedAssessment?.id === assessment.id}
                onClick={() => void handleSelectAssessment(assessment)}
              >
                <div className="cw-assessment-card-header">
                  <span className={`cw-outcome-badge cw-outcome-${assessment.outcome}`}>
                    {OUTCOME_LABELS[assessment.outcome]}
                  </span>
                  <span className="cw-assessment-date">
                    {new Date(assessment.created_at).toLocaleDateString()}
                  </span>
                </div>
                <div className="cw-assessment-card-body">
                  <strong>{assessment.result_count} requirements</strong>
                  <span>{new Date(assessment.created_at).toLocaleTimeString()}</span>
                </div>
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Assessment Results */}
      {selectedAssessment && (
        <div className="cw-assessment-results">
          <div className="cw-results-header">
            <div>
              <h4>Audit Report</h4>
              <p>
                {selectedAssessment.result_count} requirement
                {selectedAssessment.result_count === 1 ? "" : "s"} assessed. This result is saved as a
                new history entry and does not replace earlier assessments.
              </p>
            </div>
            <div className="cw-results-export-actions" style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
              <button
                className="cw-btn cw-btn-secondary"
                type="button"
                onClick={() =>
                  void downloadComplianceExport(
                    companyId,
                    tenderId,
                    selectedAssessment.id,
                    "pdf",
                  ).catch((reason: unknown) =>
                    setError(reason instanceof Error ? reason.message : "PDF export failed."),
                  )
                }
              >
                <span className="material-symbols-outlined">picture_as_pdf</span>
                Export PDF
              </button>
              <button
                className="cw-btn cw-btn-secondary"
                type="button"
                onClick={() =>
                  void downloadComplianceExport(
                    companyId,
                    tenderId,
                    selectedAssessment.id,
                    "xlsx",
                  ).catch((reason: unknown) =>
                    setError(reason instanceof Error ? reason.message : "Excel export failed."),
                  )
                }
              >
                <span className="material-symbols-outlined">table_view</span>
                Export Excel
              </button>
              <button className="cw-btn cw-btn-secondary" type="button" onClick={() => window.print()}>
                <span className="material-symbols-outlined">print</span>
                Print
              </button>
            </div>
          </div>

          <div className={`cw-result-summary cw-result-${selectedAssessment.outcome}`}>
            <span className="cw-result-summary-label">Overall Result</span>
            <strong>{OUTCOME_LABELS[selectedAssessment.outcome]}</strong>
          </div>

          <div className="cw-results-list">
            {selectedAssessment.results.map((result) => (
              <article className="cw-result-card" key={result.id}>
                <header className="cw-result-card-header">
                  <div className="cw-result-card-meta">
                    <span className="cw-result-category">
                      {result.category.replaceAll("_", " ")}
                    </span>
                    <span className="cw-result-source">
                      {result.requirement_source_document} · Page {result.requirement_source_page}
                    </span>
                  </div>
                  <span className={`cw-outcome-badge cw-outcome-${result.outcome}`}>
                    {OUTCOME_LABELS[result.outcome]}
                  </span>
                </header>

                <div className="cw-result-section">
                  <h5>Requirement</h5>
                  <blockquote>{result.requirement_wording}</blockquote>
                  <p className="cw-source-quote">{result.requirement_source_wording}</p>
                </div>

                {result.source_support_status === "insufficient" && (
                  <div className="cw-alert cw-alert-warning" role="alert">
                    <span className="material-symbols-outlined">warning</span>
                    <p>
                      This approved requirement is not fully supported by its cited source. The
                      assessment did not compare company evidence for this requirement.
                    </p>
                  </div>
                )}

                <div className="cw-result-section">
                  <h5>Comparison</h5>
                  <p>{result.comparison}</p>
                </div>

                <div className="cw-result-section">
                  <h5>Reasoning</h5>
                  <p>{result.explanation}</p>
                </div>

                <div className="cw-result-section">
                  <h5>Approved Company Evidence</h5>
                  {result.evidence_considered.length === 0 ? (
                    <p className="cw-empty-state">No company evidence was used.</p>
                  ) : (
                    <div className="cw-evidence-list">
                      {result.evidence_considered.map((evidence) => (
                        <div className="cw-evidence-item" key={evidence.evidence_id}>
                          <div className="cw-evidence-header">
                            <strong>{evidence.value}</strong>
                            <span className="cw-evidence-source">
                              {evidence.source_document} · Page {evidence.source_page}
                              {evidence.financial_year ? ` · ${evidence.financial_year}` : ""}
                            </span>
                          </div>
                          <blockquote>{evidence.source_wording}</blockquote>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </article>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
