import type { ProcessingProgress, ProcessingStep } from "../api/progress";

interface DocumentProcessingProgressProps {
  status: "pending" | "processing" | "completed" | "needs_ocr" | "failed";
  progress?: ProcessingProgress | null;
  fallbackMessage?: string;
  onCancel?: () => void;
  isCancelling?: boolean;
  cancelLabel?: string;
}

const DEFAULT_STEPS: ProcessingStep[] = [
  { key: "queued", label: "Upload & queue", status: "in_progress" },
  { key: "extract_text", label: "Extract PDF text", status: "pending" },
  { key: "ai_analysis", label: "AI analysis", status: "pending" },
  { key: "save_results", label: "Verify & save", status: "pending" },
];

function resolveProgress(
  status: DocumentProcessingProgressProps["status"],
  progress?: ProcessingProgress | null,
  fallbackMessage?: string,
): ProcessingProgress {
  if (progress) {
    return progress;
  }
  if (status === "completed") {
    return {
      percent: 100,
      current_step: "completed",
      step_label: fallbackMessage ?? "Processing complete",
      steps: DEFAULT_STEPS.map((step) => ({ ...step, status: "done" })),
    };
  }
  if (status === "failed") {
    return {
      percent: 0,
      current_step: "failed",
      step_label: fallbackMessage ?? "Processing failed",
      steps: DEFAULT_STEPS.map((step, index) => ({
        ...step,
        status: index === 0 ? "failed" : "pending",
      })),
    };
  }
  if (status === "needs_ocr") {
    return {
      percent: 100,
      current_step: "needs_ocr",
      step_label: fallbackMessage ?? "Local OCR could not read this PDF",
      steps: DEFAULT_STEPS.map((step, index) => ({
        ...step,
        status: index === 0 ? "done" : index === 1 ? "failed" : "pending",
      })),
    };
  }
  if (status === "processing") {
    return {
      percent: 15,
      current_step: "extract_text",
      step_label: fallbackMessage ?? "Processing document in background...",
      steps: DEFAULT_STEPS.map((step, index) => ({
        ...step,
        status: index === 0 ? "done" : index === 1 ? "in_progress" : "pending",
      })),
    };
  }
  return {
    percent: 5,
    current_step: "queued",
    step_label: fallbackMessage ?? "Queued for background processing",
    steps: DEFAULT_STEPS,
  };
}

export function DocumentProcessingProgress({
  status,
  progress,
  fallbackMessage,
  onCancel,
  isCancelling = false,
  cancelLabel = "Cancel",
}: DocumentProcessingProgressProps) {
  const resolved = resolveProgress(status, progress, fallbackMessage);
  const isActive = status === "pending" || status === "processing";
  const isError = status === "failed" || status === "needs_ocr";
  const toneClass = isError
    ? "is-error"
    : status === "completed"
      ? "is-complete"
      : "is-active";

  return (
    <div
      className={`doc-progress-card ${toneClass}`}
      role="region"
      aria-label="Document processing progress"
    >
      <div className="doc-progress-header">
        <div className="doc-progress-title-row">
          {isActive && <span className="doc-progress-pulse" aria-hidden="true" />}
          <span className="doc-progress-label">{resolved.step_label}</span>
        </div>
        <div className="doc-progress-actions">
          <span className="doc-progress-percent">{resolved.percent}%</span>
          {isActive && onCancel && (
            <button
              type="button"
              className="doc-progress-cancel"
              disabled={isCancelling}
              onClick={onCancel}
            >
              {isCancelling ? "Deleting…" : cancelLabel}
            </button>
          )}
        </div>
      </div>

      <div
        className="doc-progress-track"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={resolved.percent}
      >
        <div
          className={`doc-progress-fill ${isActive ? "is-animated" : ""}`}
          style={{ width: `${Math.max(4, resolved.percent)}%` }}
        />
      </div>

      <ol className="doc-progress-steps">
        {resolved.steps.map((step, index) => (
          <li key={step.key} className={`doc-progress-step step-${step.status}`}>
            <span className="doc-progress-step-badge" aria-hidden="true">
              {step.status === "done"
                ? "✓"
                : step.status === "failed"
                  ? "!"
                  : index + 1}
            </span>
            <span className="doc-progress-step-text">{step.label}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}
