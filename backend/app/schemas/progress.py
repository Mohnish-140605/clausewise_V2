from typing import Literal

from pydantic import BaseModel, Field


ProgressStepKey = Literal["queued", "extract_text", "ai_analysis", "save_results"]
ProgressStepStatus = Literal["pending", "in_progress", "done", "failed"]


class ProcessingStep(BaseModel):
    key: ProgressStepKey
    label: str
    status: ProgressStepStatus


class ProcessingProgress(BaseModel):
    percent: int = Field(ge=0, le=100)
    current_step: Literal[
        "queued",
        "extract_text",
        "ai_analysis",
        "save_results",
        "completed",
        "needs_ocr",
        "failed",
    ]
    step_label: str
    steps: list[ProcessingStep]
