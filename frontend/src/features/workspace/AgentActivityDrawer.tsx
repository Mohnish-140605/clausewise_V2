import { useEffect, useState } from "react";

import { listTenders } from "../../api/tenders";
import type { Tender } from "../../api/tenders";
import { listWorkflows, resumeWorkflow, retryWorkflow } from "../../api/workflows";
import type { WorkflowRun, WorkflowStatus } from "../../api/workflows";
import {
  WORKFLOW_STAGE_LABELS,
  WORKFLOW_TIMELINE_STAGES,
  describeWorkflowEvent,
  formatWorkflowEventTime,
} from "../tenders/workflowEvents";

export interface TenderWorkflowSummary {
  tender: Tender;
  workflow: WorkflowRun;
}

interface AgentActivityDrawerProps {
  companyId: string;
  isOpen: boolean;
  onClose: () => void;
  onOpenTender: (tenderId: string) => void;
  onCountsChange?: (counts: { paused: number; failed: number; active: number }) => void;
}

const STATUS_LABELS: Record<WorkflowStatus, string> = {
  queued: "Queued",
  running: "In progress",
  waiting_for_review: "Waiting for human review",
  waiting_for_job: "Waiting for document processing",
  failed: "Failed",
  completed: "Completed",
};

export default function AgentActivityDrawer({
  companyId,
  isOpen,
  onClose,
  onOpenTender,
  onCountsChange,
}: AgentActivityDrawerProps) {
  const [runs, setRuns] = useState<TenderWorkflowSummary[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [busyId, setBusyId] = useState("");
  const [error, setError] = useState("");
  const [reloadTick, setReloadTick] = useState(0);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setError("");
    listTenders(companyId)
      .then(async (tenders) => {
        const workflowsByTender = await Promise.all(
          tenders.map(async (tender) => {
            const workflows = await listWorkflows(companyId, tender.id);
            return workflows.map((workflow) => ({ tender, workflow }));
          }),
        );
        if (!active) return;
        const flattened = workflowsByTender
          .flat()
          .sort(
            (a, b) =>
              Date.parse(b.workflow.updated_at) - Date.parse(a.workflow.updated_at),
          );
        setRuns(flattened);
        if (onCountsChange) {
          onCountsChange({
            paused: flattened.filter((item) => item.workflow.status === "waiting_for_review")
              .length,
            failed: flattened.filter((item) => item.workflow.status === "failed").length,
            active: flattened.filter(
              (item) =>
                item.workflow.status === "queued" ||
                item.workflow.status === "running" ||
                item.workflow.status === "waiting_for_job",
            ).length,
          });
        }
      })
      .catch((reason: unknown) => {
        if (active) {
          setError(
            reason instanceof Error ? reason.message : "Could not load workflow activity.",
          );
        }
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [companyId, isOpen, reloadTick, onCountsChange]);

  async function handleResume(item: TenderWorkflowSummary) {
    setBusyId(item.workflow.id);
    setError("");
    try {
      await resumeWorkflow(companyId, item.tender.id, item.workflow.id);
      setReloadTick((v) => v + 1);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not resume workflow.");
    } finally {
      setBusyId("");
    }
  }

  async function handleRetry(item: TenderWorkflowSummary) {
    setBusyId(item.workflow.id);
    setError("");
    try {
      await retryWorkflow(companyId, item.tender.id, item.workflow.id);
      setReloadTick((v) => v + 1);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not retry workflow.");
    } finally {
      setBusyId("");
    }
  }

  if (!isOpen) return null;

  return (
    <div className="cw-drawer-backdrop" role="presentation" onClick={onClose}>
      <aside
        className="cw-drawer"
        role="dialog"
        aria-modal="true"
        aria-label="Agent Activity"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="cw-drawer-header">
          <div>
            <p className="eyebrow">LangGraph orchestration</p>
            <h2>Agent Activity</h2>
          </div>
          <button className="button button-secondary" type="button" onClick={onClose}>
            Close
          </button>
        </header>

        <div className="cw-drawer-body">
          {error && (
            <div className="notice notice-error" role="alert">
              {error}
            </div>
          )}

          {isLoading ? (
            <p className="notice" role="status">
              Loading workflow runs…
            </p>
          ) : runs.length === 0 ? (
            <p className="empty-state">
              No LangGraph workflow runs recorded for this company yet. Start one from a tender&apos;s Compliance Check step.
            </p>
          ) : (
            <div className="cw-drawer-runs">
              {runs.map((item) => {
                const { tender, workflow } = item;
                const currentIdx = WORKFLOW_TIMELINE_STAGES.indexOf(
                  workflow.current_stage as (typeof WORKFLOW_TIMELINE_STAGES)[number],
                );
                return (
                  <article
                    key={workflow.id}
                    className={`cw-drawer-run-card cw-drawer-run-${workflow.status}`}
                  >
                    <div className="cw-drawer-run-top">
                      <span className={`status-chip status-${workflow.status}`}>
                        {STATUS_LABELS[workflow.status]}
                      </span>
                      <span className="cw-stage-label">
                        {WORKFLOW_STAGE_LABELS[workflow.current_stage] ?? workflow.current_stage}
                      </span>
                    </div>

                    <h3>{tender.title}</h3>

                    <ol className="cw-mini-timeline" aria-label="Workflow stages">
                      {WORKFLOW_TIMELINE_STAGES.map((stage, idx) => {
                        const state =
                          workflow.status === "completed" || idx < currentIdx
                            ? "done"
                            : idx === currentIdx
                              ? "current"
                              : "upcoming";
                        return (
                          <li
                            key={stage}
                            className={`cw-mini-step cw-mini-step-${state}`}
                            title={WORKFLOW_STAGE_LABELS[stage]}
                          >
                            {WORKFLOW_STAGE_LABELS[stage]}
                          </li>
                        );
                      })}
                    </ol>

                    {workflow.error_message && (
                      <p className="notice notice-error" role="alert">
                        {workflow.error_message}
                      </p>
                    )}

                    {workflow.events.length > 0 && (
                      <p className="cw-drawer-latest-event">
                        Latest: {describeWorkflowEvent(workflow.events[workflow.events.length - 1])} ·{" "}
                        {formatWorkflowEventTime(
                          workflow.events[workflow.events.length - 1].created_at,
                        )}
                      </p>
                    )}

                    <div className="cw-drawer-actions">
                      <button
                        className="button button-secondary"
                        type="button"
                        onClick={() => {
                          onOpenTender(tender.id);
                          onClose();
                        }}
                      >
                        Open tender
                      </button>

                      {workflow.status === "waiting_for_review" && (
                        <button
                          className="button button-primary"
                          type="button"
                          disabled={busyId === workflow.id}
                          onClick={() => void handleResume(item)}
                        >
                          {busyId === workflow.id ? "Resuming…" : "Resume after review"}
                        </button>
                      )}

                      {workflow.status === "failed" && (
                        <button
                          className="button button-primary"
                          type="button"
                          disabled={busyId === workflow.id}
                          onClick={() => void handleRetry(item)}
                        >
                          {busyId === workflow.id ? "Retrying…" : "Retry workflow"}
                        </button>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
          )}

          <section className="cw-drawer-agents-summary">
            <h3>Agents &amp; deterministic rules engine</h3>
            <ul>
              <li>
                <strong>Company Evidence Agent:</strong> Extracts turnover, experience &amp;
                certificates as Pending candidates.
              </li>
              <li>
                <strong>Tender Analysis Agent:</strong> Extracts page-cited clauses from original
                tenders for human review.
              </li>
              <li>
                <strong>Corrigendum Analysis Agent:</strong> Compares revisions against the
                approved baseline.
              </li>
              <li>
                <strong>Compliance Assessment Engine:</strong> Applies deterministic Python rules
                to approved records only.
              </li>
            </ul>
          </section>
        </div>
      </aside>
    </div>
  );
}
