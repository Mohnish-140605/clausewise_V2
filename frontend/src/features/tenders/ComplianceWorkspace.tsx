import { useEffect, useState } from "react";

import {
  createComplianceAssessment,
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
    <section className="compliance-workspace" aria-labelledby="compliance-title">
      <div className="corrigendum-heading">
        <div>
          <h3 id="compliance-title">Compliance assessment</h3>
          <p>
            The coordinated workflow processes tender documents, pauses for human review, and
            assesses only approved requirements and evidence.
          </p>
        </div>
      </div>
      {error && <p className="form-message form-error" role="alert">{error}</p>}

      <div className="workflow-panel">
        <h4>Tender-to-compliance workflow</h4>
        <p>Select the company documents to process. Uploaded corrigenda are handled in sequence.</p>
        {!isLoading && tenderDocuments && !hasOriginalTender && (
          <div className="workflow-prerequisite" role="status">
            <p>Upload an original tender PDF before starting this workflow.</p>
            {onNavigateToTenderUpload && (
              <button
                className="button button-secondary"
                type="button"
                onClick={onNavigateToTenderUpload}
              >
                Open this tender to upload its original PDF
              </button>
            )}
          </div>
        )}
        {companyDocuments.length === 0 ? (
          <p className="empty-state">Upload company documents in the company workspace to include evidence.</p>
        ) : (
          <fieldset className="workflow-document-list" disabled={hasActiveWorkflow || isLoading}>
            <legend>Company evidence documents</legend>
            {companyDocuments.map((document) => (
              <label key={document.id} className="workflow-document-option">
                <input
                  type="checkbox"
                  checked={selectedDocumentIds.includes(document.id)}
                  onChange={() => toggleDocument(document.id)}
                />
                <span>{document.original_filename}</span>
                <span className={`review-status review-status-${document.extraction_status}`}>
                  {document.extraction_status.replaceAll("_", " ")}
                </span>
              </label>
            ))}
          </fieldset>
        )}
        <button
          className="button button-primary"
          type="button"
          disabled={isStartingWorkflow || isLoading || hasActiveWorkflow || !hasOriginalTender}
          onClick={() => void handleStartWorkflow()}
        >
          {isStartingWorkflow ? "Starting…" : "Start tender-to-compliance workflow"}
        </button>

        {latestWorkflow && (
          <div className="workflow-status" aria-live="polite">
            <div className="requirement-card-heading">
              <strong>Workflow {WORKFLOW_STATUS_LABELS[latestWorkflow.status]}</strong>
              <span className={`review-status review-status-${latestWorkflow.status}`}>
                {WORKFLOW_STATUS_LABELS[latestWorkflow.status]}
              </span>
            </div>
            <p>
              Current stage:{" "}
              {WORKFLOW_STAGE_LABELS[latestWorkflow.current_stage] ??
                latestWorkflow.current_stage.replaceAll("_", " ")}
            </p>
            {latestWorkflow.completed_stages.length > 0 && (
              <p>Completed: {latestWorkflow.completed_stages.join(", ").replaceAll("_", " ")}</p>
            )}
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
            {latestWorkflow.status === "failed" && (
              <>
                <p className="form-message form-error" role="alert">
                  {latestWorkflow.error_message ?? "The workflow failed."}
                </p>
                <button
                  className="button button-secondary"
                  type="button"
                  disabled={workflowActionId === latestWorkflow.id}
                  onClick={() => void handleWorkflowAction(latestWorkflow, "retry")}
                >
                  {workflowActionId === latestWorkflow.id ? "Retrying…" : "Retry workflow"}
                </button>
              </>
            )}
            {latestWorkflow.status === "waiting_for_review" && (
              <button
                className="button button-secondary"
                type="button"
                disabled={workflowActionId === latestWorkflow.id}
                onClick={() => void handleWorkflowAction(latestWorkflow, "resume")}
              >
                {workflowActionId === latestWorkflow.id ? "Resuming…" : "Resume after review"}
              </button>
            )}
            {latestWorkflow.status === "completed" && latestWorkflow.assessment_id && (
              <p>Final assessment: {latestWorkflow.assessment_id}</p>
            )}
            <section className="workflow-event-history" aria-labelledby="workflow-events-title">
              <h5 id="workflow-events-title">Workflow activity</h5>
              {latestWorkflow.events.length === 0 ? (
                <p className="empty-state">No workflow events have been recorded yet.</p>
              ) : (
                <ol className="workflow-event-list" aria-label="Workflow event history">
                  {chronologicalWorkflowEvents(latestWorkflow.events).map((event) => {
                    const outcome = workflowEventOutcome(event);
                    const outcomeLabel =
                      outcome === "success"
                        ? "Successful"
                        : outcome === "failed"
                          ? "Failed"
                          : "Pending";
                    const statusClass = outcome === "success" ? "completed" : outcome;
                    return (
                      <li
                        className={`workflow-event-item workflow-event-${outcome}`}
                        key={event.id}
                      >
                        <div className="workflow-event-heading">
                          <strong>{describeWorkflowEvent(event)}</strong>
                          <span className={`review-status review-status-${statusClass}`}>
                            {outcomeLabel}
                          </span>
                        </div>
                        <time dateTime={event.created_at}>
                          {formatWorkflowEventTime(event.created_at)}
                        </time>
                      </li>
                    );
                  })}
                </ol>
              )}
            </section>
          </div>
        )}
      </div>

      <div className="corrigendum-heading">
        <h4>Assessment history</h4>
        <button
          className="button button-secondary"
          type="button"
          disabled={isRunning || isLoading || hasActiveWorkflow}
          onClick={() => void handleRunAssessment()}
        >
          {isRunning ? "Assessing…" : "Run assessment directly"}
        </button>
      </div>
      <div className="assessment-history">
        {isLoading ? (
          <p role="status">Loading assessment history…</p>
        ) : assessments.length === 0 ? (
          <p className="empty-state">No assessments have been run for this tender.</p>
        ) : (
          <ul className="assessment-history-list">
            {assessments.map((assessment) => (
              <li key={assessment.id}>
                <button
                  type="button"
                  className="button button-secondary"
                  aria-pressed={selectedAssessment?.id === assessment.id}
                  onClick={() => void handleSelectAssessment(assessment)}
                >
                  {OUTCOME_LABELS[assessment.outcome]} ·{" "}
                  {new Date(assessment.created_at).toLocaleString()} ·{" "}
                  {assessment.result_count} requirements
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {selectedAssessment && (
        <div className="assessment-results">
          <h4>
            Result: {OUTCOME_LABELS[selectedAssessment.outcome]}
          </h4>
          <p>
            {selectedAssessment.result_count} requirement
            {selectedAssessment.result_count === 1 ? "" : "s"} assessed. This result is saved as a
            new history entry and does not replace earlier assessments.
          </p>
          <ul className="requirement-list">
            {selectedAssessment.results.map((result) => (
              <li className="requirement-card" key={result.id}>
                <div className="requirement-card-heading">
                  <span>{result.category.replaceAll("_", " ")}</span>
                  <span className={`review-status review-status-${result.outcome}`} role="status">
                    {OUTCOME_LABELS[result.outcome]}
                  </span>
                </div>
                <blockquote>{result.requirement_wording}</blockquote>
                <p className="source-reference">
                  Requirement source: {result.requirement_source_document} · Page{" "}
                  {result.requirement_source_page}
                </p>
                <blockquote>
                  <strong>Cited source wording:</strong> {result.requirement_source_wording}
                </blockquote>
                {result.source_support_status === "insufficient" && (
                  <p className="form-message form-error" role="alert">
                    This approved requirement is not fully supported by its cited source. The
                    assessment did not compare company evidence for this requirement.
                  </p>
                )}
                <p><strong>Comparison:</strong> {result.comparison}</p>
                <p><strong>Reasoning:</strong> {result.explanation}</p>
                <div>
                  <strong>Approved company evidence considered</strong>
                  {result.evidence_considered.length === 0 ? (
                    <p className="workspace-note">No company evidence was used.</p>
                  ) : (
                    <ul>
                      {result.evidence_considered.map((evidence) => (
                        <li key={evidence.evidence_id}>
                          <p>{evidence.value}</p>
                          <p className="source-reference">
                            {evidence.source_document} · Page {evidence.source_page}
                            {evidence.financial_year ? ` · ${evidence.financial_year}` : ""}
                          </p>
                          <blockquote>{evidence.source_wording}</blockquote>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
