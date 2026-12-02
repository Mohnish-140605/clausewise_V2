import type { WorkflowEvent } from "../../api/workflows";

export type WorkflowEventOutcome = "success" | "pending" | "failed";

export const WORKFLOW_STAGE_LABELS: Record<string, string> = {
  validate: "Validating company and tender",
  original_analysis: "Analyzing original tender",
  original_review: "Reviewing original requirements",
  confirm_no_changes: "Confirming no corrigendum changes",
  source_validation: "Validating approved sources",
  compliance_assessment: "Assessing compliance",
  completed: "Workflow complete",
};

export const WORKFLOW_TIMELINE_STAGES = [
  "validate",
  "original_analysis",
  "original_review",
  "corrigendum_analysis",
  "corrigendum_review",
  "source_validation",
  "compliance_assessment",
  "completed",
] as const;

function eventDecision(event: WorkflowEvent): string | null {
  const detailDecision =
    typeof event.details.decision === "string" ? event.details.decision.toLowerCase() : "";
  if (["approved", "rejected", "confirmed_no_changes"].includes(detailDecision)) {
    return detailDecision;
  }
  if (event.event_type.endsWith("_approved")) return "approved";
  if (event.event_type.endsWith("_rejected")) return "rejected";
  return null;
}

function reviewSubject(event: WorkflowEvent): string {
  const stage = event.stage ?? "";
  const type = event.event_type.toLowerCase();
  if (stage === "confirm_no_changes") return "Corrigendum no-change confirmation";
  if (stage === "requirement_review" || type.includes("requirement")) {
    return "Tender requirement";
  }
  if (stage === "corrigendum_review" || type.includes("corrigendum")) {
    return "Corrigendum change";
  }
  if (stage === "evidence_review" || type.includes("evidence")) return "Company evidence";
  return "Review decision";
}

export function describeWorkflowEvent(event: WorkflowEvent): string {
  const decision = eventDecision(event);
  if (decision === "approved") return `${reviewSubject(event)} approved.`;
  if (decision === "rejected") return `${reviewSubject(event)} rejected.`;
  if (decision === "confirmed_no_changes") {
    return "Corrigendum confirmed as containing no changes.";
  }

  const stage =
    (event.stage &&
      (WORKFLOW_STAGE_LABELS[event.stage] ??
        event.stage.replaceAll("_", " "))) ||
    "workflow";
  switch (event.event_type) {
    case "workflow_created":
      return "Workflow started.";
    case "stage_started":
      return `Stage started: ${stage}.`;
    case "stage_completed":
      return `Stage completed: ${stage}.`;
    case "workflow_paused":
      return `Workflow paused while waiting for ${stage.replace(/^reviewing /, "")}.`;
    case "workflow_resume_requested":
      if (event.details.source === "human_review") {
        return "Human review submitted; workflow resuming.";
      }
      if (event.details.source === "job_completed") {
        return "Document processing completed; workflow resuming.";
      }
      return "Workflow resume requested.";
    case "workflow_retry_requested": {
      const retryCount =
        typeof event.details.retry_count === "number"
          ? ` (attempt ${event.details.retry_count})`
          : "";
      return `Workflow retry requested${retryCount}.`;
    }
    case "workflow_failed": {
      const errorCode =
        typeof event.details.error_code === "string" ? `: ${event.details.error_code}` : "";
      return `Workflow failed${errorCode}.`;
    }
    case "workflow_completed":
      return "Workflow completed.";
    default:
      return `${event.event_type.replaceAll("_", " ")}.`;
  }
}

export function workflowEventOutcome(event: WorkflowEvent): WorkflowEventOutcome {
  const decision = eventDecision(event);
  if (decision === "rejected" || event.event_type === "workflow_failed") return "failed";
  if (
    decision === "approved" ||
    decision === "confirmed_no_changes" ||
    event.event_type === "stage_completed" ||
    event.event_type === "workflow_completed"
  ) {
    return "success";
  }
  return "pending";
}

export function chronologicalWorkflowEvents(events: WorkflowEvent[]): WorkflowEvent[] {
  return [...events].sort((first, second) => {
    const timeDifference = Date.parse(first.created_at) - Date.parse(second.created_at);
    return Number.isNaN(timeDifference) || timeDifference === 0
      ? first.id.localeCompare(second.id)
      : timeDifference;
  });
}

export function formatWorkflowEventTime(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Time unavailable" : date.toLocaleString();
}
