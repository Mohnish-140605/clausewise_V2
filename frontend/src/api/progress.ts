export type ProgressStepKey = "queued" | "extract_text" | "ai_analysis" | "save_results";
export type ProgressStepStatus = "pending" | "in_progress" | "done" | "failed";

export interface ProcessingStep {
  key: ProgressStepKey;
  label: string;
  status: ProgressStepStatus;
}

export interface ProcessingProgress {
  percent: number;
  current_step:
    | ProgressStepKey
    | "completed"
    | "needs_ocr"
    | "failed";
  step_label: string;
  steps: ProcessingStep[];
}
