import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";

import {
  deleteTenderDocument,
  createTender,
  confirmNoTenderRequirements,
  editTenderRequirement,
  listTenderDocuments,
  listTenderRequirements,
  listTenders,
  listCorrigenda,
  listRequirementHistory,
  retryTenderAnalysis,
  reviewTenderRequirement,
  uploadTenderDocument,
} from "../../api/tenders";
import type {
  Tender,
  TenderDocument,
  TenderRequirementDecision,
  TenderRequirement,
  TenderRequirementChange,
} from "../../api/tenders";
import ComplianceWorkspace from "./ComplianceWorkspace";
import CorrigendumWorkspace from "./CorrigendumWorkspace";
import { DocumentProcessingProgress } from "../../components/DocumentProcessingProgress";

interface TenderWorkspaceProps {
  companyId: string;
  initialTenderId?: string | null;
  initialStep?: number;
}

export default function TenderWorkspace({
  companyId,
  initialTenderId,
  initialStep = 1,
}: TenderWorkspaceProps) {
  const [tenders, setTenders] = useState<Tender[]>([]);
  const [selectedTenderId, setSelectedTenderId] = useState("");
  const [title, setTitle] = useState("");
  const [tenderNumber, setTenderNumber] = useState("");
  const [documents, setDocuments] = useState<TenderDocument[]>([]);
  const [requirements, setRequirements] = useState<TenderRequirement[]>([]);
  const [corrigenda, setCorrigenda] = useState<TenderDocument[]>([]);
  const [requirementHistory, setRequirementHistory] = useState<TenderRequirementChange[]>([]);
  const [activeStep, setActiveStep] = useState(initialStep);
  const [editingRequirementId, setEditingRequirementId] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState("");
  const [savingRequirementId, setSavingRequirementId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isCreating, setIsCreating] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [isConfirmingNoRequirements, setIsConfirmingNoRequirements] = useState(false);
  const [success, setSuccess] = useState("");

  useEffect(() => {
    setActiveStep(initialStep);
  }, [initialStep]);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setError("");
    listTenders(companyId)
      .then((loaded) => {
        if (!active) return;
        setTenders(loaded);
        setSelectedTenderId((current) =>
          loaded.some((tender) => tender.id === initialTenderId)
            ? initialTenderId ?? ""
            : loaded.some((tender) => tender.id === current)
              ? current
              : (loaded[0]?.id ?? ""),
        );
        setIsLoading(false);
      })
      .catch((reason: unknown) => {
        if (!active) return;
        setError(reason instanceof Error ? reason.message : "Could not load tenders.");
        setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [companyId, initialTenderId]);

  const refreshSelectedTender = useCallback(async () => {
    if (!selectedTenderId) {
      setDocuments([]);
      setRequirements([]);
      return;
    }
    try {
      const [loadedDocuments, loadedRequirements, loadedCorrigenda, loadedHistory] = await Promise.all([
        listTenderDocuments(companyId, selectedTenderId),
        listTenderRequirements(companyId, selectedTenderId),
        listCorrigenda(companyId, selectedTenderId),
        listRequirementHistory(companyId, selectedTenderId),
      ]);
      setDocuments(loadedDocuments);
      setRequirements(loadedRequirements);
      setCorrigenda(loadedCorrigenda);
      setRequirementHistory(loadedHistory);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load tender details.");
    }
  }, [companyId, selectedTenderId]);

  useEffect(() => {
    void refreshSelectedTender();
  }, [refreshSelectedTender]);

  const hasActiveProcessing = documents.some(
    (document) =>
      document.extraction_status === "pending" ||
      document.extraction_status === "processing",
  );

  useEffect(() => {
    if (!selectedTenderId || !hasActiveProcessing) return;
    const timer = window.setInterval(() => {
      void refreshSelectedTender();
    }, 1500);
    return () => window.clearInterval(timer);
  }, [hasActiveProcessing, refreshSelectedTender, selectedTenderId]);

  async function handleCreateTender(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsCreating(true);
    setError("");
    setSuccess("");
    try {
      const tender = await createTender(companyId, {
        title: title.trim(),
        ...(tenderNumber.trim() ? { tender_number: tenderNumber.trim() } : {}),
      });
      setTenders((current) => [tender, ...current]);
      setSelectedTenderId(tender.id);
      setTitle("");
      setTenderNumber("");
      setSuccess("Tender created.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create the tender.");
    } finally {
      setIsCreating(false);
    }
  }

  async function handleUpload(file: File | undefined) {
    if (!file || !selectedTenderId) return;
    setIsUploading(true);
    setError("");
    setSuccess("");
    try {
      await uploadTenderDocument(companyId, selectedTenderId, file);
      setSuccess("Original tender PDF uploaded. Analysis is processing.");
      await refreshSelectedTender();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not upload the PDF.");
    } finally {
      setIsUploading(false);
    }
  }

  async function handleRetry(documentId: string) {
    setError("");
    setSuccess("");
    try {
      await retryTenderAnalysis(companyId, selectedTenderId, documentId);
      setSuccess("Tender analysis started.");
      await refreshSelectedTender();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not retry tender analysis.");
    }
  }

  async function handleCancel(documentId: string) {
    setError("");
    setSuccess("");
    try {
      await deleteTenderDocument(companyId, selectedTenderId, documentId);
      setSuccess("Document cancelled and removed from the tender.");
      await refreshSelectedTender();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not remove the tender document.");
    }
  }

  async function handleConfirmNoRequirements(documentId: string) {
    setIsConfirmingNoRequirements(true);
    setError("");
    setSuccess("");
    try {
      const updated = await confirmNoTenderRequirements(
        companyId,
        selectedTenderId,
        documentId,
      );
      setDocuments((current) =>
        current.map((document) => (document.id === updated.id ? updated : document)),
      );
      setSuccess("No requirements confirmed after reviewing the source PDF.");
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Could not confirm that the original tender has no requirements.",
      );
    } finally {
      setIsConfirmingNoRequirements(false);
    }
  }

  async function handleSaveRequirementEdit(requirement: TenderRequirement) {
    setSavingRequirementId(requirement.id);
    setError("");
    setSuccess("");
    try {
      const updated = await editTenderRequirement(
        companyId,
        selectedTenderId,
        requirement.id,
        editDraft,
      );
      setRequirements((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
      setEditingRequirementId(null);
      setSuccess("Edited wording saved. Review it before approving.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save requirement edits.");
    } finally {
      setSavingRequirementId(null);
    }
  }

  async function handleReviewRequirement(
    requirement: TenderRequirement,
    decision: TenderRequirementDecision,
  ) {
    setSavingRequirementId(requirement.id);
    setError("");
    setSuccess("");
    try {
      const updated = await reviewTenderRequirement(
        companyId,
        selectedTenderId,
        requirement.id,
        decision,
      );
      setRequirements((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
      setSuccess(
        decision === "approved"
          ? "Requirement approved and marked verified."
          : "Requirement rejected.",
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save the review decision.");
    } finally {
      setSavingRequirementId(null);
    }
  }

  const selectedTender = tenders.find((tender) => tender.id === selectedTenderId);
  const originalDocument = documents.find((document) => document.document_kind === "original");

  return (
    <section className="tender-workspace" aria-labelledby="tender-workspace-title">
      <div className="tender-workspace-heading">
        <div>
          <p className="eyebrow">Tender management</p>
          <h2 id="tender-workspace-title">Tenders</h2>
          <p className="lede">Organize tenders and review sourced analysis of the original PDF.</p>
        </div>
      </div>

      <nav className="tender-stepper" aria-label="Tender evaluation steps">
        {[
          [1, "Original clauses"],
          [2, "Corrigenda"],
          [3, "Compliance check"],
          [4, "Versions & snapshots"],
        ].map(([step, label]) => (
          <button
            key={step}
            type="button"
            className={`tender-step${activeStep === Number(step) ? " is-current" : ""}`}
            aria-current={activeStep === Number(step) ? "step" : undefined}
            onClick={() => setActiveStep(Number(step))}
          >
            <span>{step}</span>
            {label}
          </button>
        ))}
      </nav>

      {error && (
        <p className="form-message form-error" role="alert">
          {error}
        </p>
      )}
      {success && (
        <p className="form-message form-success" role="status">
          {success}
        </p>
      )}

      <div className="tender-grid">
        <section className="panel" aria-labelledby="tender-list-title">
          <div className="panel-heading">
            <div className="panel-icon" aria-hidden="true">
              ▣
            </div>
            <div>
              <h3 id="tender-list-title">Company tenders</h3>
              <p>Select a tender or create a new record.</p>
            </div>
          </div>
          {isLoading ? (
            <p role="status" className="notice">Loading tenders…</p>
          ) : tenders.length === 0 ? (
            <p className="empty-state">No tenders for this company yet.</p>
          ) : (
            <ul className="tender-list">
              {tenders.map((tender) => (
                <li key={tender.id}>
                  <button
                    className={`tender-list-item${selectedTenderId === tender.id ? " is-selected" : ""}`}
                    type="button"
                    onClick={() => setSelectedTenderId(tender.id)}
                  >
                    <span className="tender-list-title">{tender.title}</span>
                    <span className="tender-list-meta">
                      {tender.tender_number || "Tender number not provided"}
                      {tenders.some(
                        (other) =>
                          other.id !== tender.id &&
                          other.title === tender.title &&
                          (other.tender_number || "Tender number not provided") ===
                            (tender.tender_number || "Tender number not provided"),
                      ) && ` · Record ${tender.id.slice(0, 8)}`}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}

          <form className="tender-create-form" onSubmit={handleCreateTender}>
            <label className="field-label" htmlFor="tender-title">
              Tender title <span aria-hidden="true">*</span>
            </label>
            <input
              id="tender-title"
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              maxLength={250}
              placeholder="e.g. Road improvement works"
              required
            />
            <label className="field-label" htmlFor="tender-number">
              Tender number <span className="optional">(optional)</span>
            </label>
            <input
              id="tender-number"
              value={tenderNumber}
              onChange={(event) => setTenderNumber(event.target.value)}
              maxLength={120}
              placeholder="e.g. PWD-2026-01"
            />
            <button className="button button-primary" disabled={isCreating || !title.trim()}>
              {isCreating ? "Creating…" : "Create tender"}
            </button>
          </form>
        </section>

        <section className="panel tender-detail-panel" aria-labelledby="tender-detail-title">
          <div className="panel-heading">
            <div className="panel-icon panel-icon-accent" aria-hidden="true">
              S{activeStep}
            </div>
            <div>
              <h3 id="tender-detail-title">{selectedTender?.title ?? "Tender details"}</h3>
              <p>
                {activeStep === 1 &&
                  (selectedTender?.procuring_entity ??
                    "Upload the original tender document and review extracted clauses.")}
                {activeStep === 2 &&
                  "Compare sequential corrigenda against your approved baseline."}
                {activeStep === 3 &&
                  "Compare approved company evidence against the latest approved tender version."}
                {activeStep === 4 &&
                  "Review preserved tender requirement versions and assessment history."}
              </p>
            </div>
          </div>

          {!selectedTender ? (
            <p className="empty-state">Create or select a tender to continue.</p>
          ) : (
            <>
              {selectedTender.tender_number && (
                <p className="tender-number">Tender no. {selectedTender.tender_number}</p>
              )}

              {activeStep === 1 && (
                <div id="tender-step-1" className="tender-step-body">
                  {originalDocument ? (
                <div className="document-card">
                  <div className="document-card-heading">
                    <div>
                      <strong>{originalDocument.original_filename}</strong>
                      <span>{formatBytes(originalDocument.size_bytes)}</span>
                    </div>
                    <span
                      className={`status-chip status-${originalDocument.extraction_status}`}
                      role="status"
                    >
                      {statusLabel(originalDocument.extraction_status)}
                    </span>
                  </div>
                  {originalDocument.extraction_error && (
                    <p className="form-message form-error" role="alert">
                      {originalDocument.extraction_error}
                    </p>
                  )}
                  {originalDocument.extraction_status === "failed" && (
                    <button
                      className="button button-secondary retry-button"
                      onClick={() => void handleRetry(originalDocument.id)}
                    >
                      Retry processing
                    </button>
                  )}
                  {originalDocument.extraction_status === "completed" &&
                    requirements.length === 0 && (
                      <button
                        className="button button-secondary retry-button"
                        onClick={() => void handleRetry(originalDocument.id)}
                      >
                        Reanalyze original PDF
                      </button>
                    )}
                  {originalDocument.latest_analysis?.findings.map((finding, index) => (
                    <p
                      className={`analysis-finding${finding.status === "not_found" || finding.status === "needs_ocr" || finding.category === "empty_result" ? " finding-warning" : ""}`}
                      key={`${finding.category}-${index}`}
                    >
                      <strong>{finding.category.replaceAll("_", " ")}:</strong> {finding.message}
                    </p>
                  ))}
                </div>
              ) : (
                <div className="upload-card">
                  <label className="field-label" htmlFor="tender-pdf">
                    Original tender PDF
                  </label>
                  <input
                    id="tender-pdf"
                    type="file"
                    accept=".pdf,.docx,.xlsx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    disabled={isUploading}
                    onChange={(event) => {
                      void handleUpload(event.target.files?.[0]);
                      event.currentTarget.value = "";
                    }}
                  />
                  <p className="workspace-note">
                    PDF only. Files are stored privately and analyzed asynchronously.
                  </p>
                  {isUploading && <p role="status">Uploading PDF…</p>}
                </div>
              )}

              <div className="requirements-section">
                <h4>Extracted requirement candidates</h4>
                {originalDocument && originalDocument.extraction_status !== "completed" && (
                  <DocumentProcessingProgress
                    status={originalDocument.extraction_status}
                    progress={originalDocument.progress}
                    onCancel={() => void handleCancel(originalDocument.id)}
                    cancelLabel="Cancel and delete"
                  />
                )}
                {originalDocument?.extraction_status === "pending" ||
                originalDocument?.extraction_status === "processing" ? (
                  <p role="status" className="notice">
                    Extracting PDF text and identifying requirement passages…
                  </p>
                ) : requirements.length === 0 ? (
                  <>
                    <p className="empty-state">
                      No requirement candidates were extracted. The rule-based check is only a
                      warning and cannot establish that the PDF has no requirements. Review every
                      source page before confirming this result.
                    </p>
                    {originalDocument?.extraction_status === "completed" &&
                      originalDocument.latest_analysis &&
                      (originalDocument.latest_analysis.no_requirements_reviewed_at ? (
                        <p className="candidate-label" role="status">
                          No requirements confirmed after human source review.
                        </p>
                      ) : (
                        <div className="requirement-actions">
                          <button
                            className="button button-secondary"
                            type="button"
                            disabled={isConfirmingNoRequirements}
                            onClick={() =>
                              void handleConfirmNoRequirements(originalDocument.id)
                            }
                          >
                            {isConfirmingNoRequirements
                              ? "Confirming…"
                              : "I reviewed the source and confirm no requirements"}
                          </button>
                        </div>
                      ))}
                  </>
                ) : (
                  <ul className="requirement-list">
                    {requirements.map((requirement) => (
                      <li key={requirement.id} className="requirement-card">
                        <div className="requirement-card-heading">
                          <span>{requirement.category.replaceAll("_", " ")}</span>
                          <span
                            className={`review-status review-status-${requirement.review_status}`}
                            role="status"
                          >
                            {requirement.review_status}
                          </span>
                        </div>
                        <p className="source-reference">
                          Source: {requirement.source_document} · Page {requirement.source_page}
                        </p>
                        <blockquote>
                          <strong>Original wording:</strong> {requirement.original_wording}
                        </blockquote>
                        {requirement.reviewed_wording && (
                          <blockquote>
                            <strong>Edited wording:</strong> {requirement.reviewed_wording}
                          </blockquote>
                        )}
                        {requirement.review_status === "pending" ? (
                          editingRequirementId === requirement.id ? (
                            <div className="requirement-edit">
                              <label className="field-label" htmlFor={`requirement-edit-${requirement.id}`}>
                                Edit extracted requirement
                              </label>
                              <textarea
                                id={`requirement-edit-${requirement.id}`}
                                value={editDraft}
                                maxLength={10_000}
                                onChange={(event) => setEditDraft(event.target.value)}
                              />
                              <div className="requirement-actions">
                                <button
                                  className="button button-primary"
                                  type="button"
                                  disabled={savingRequirementId === requirement.id || !editDraft.trim()}
                                  onClick={() => void handleSaveRequirementEdit(requirement)}
                                >
                                  {savingRequirementId === requirement.id ? "Saving…" : "Save edit"}
                                </button>
                                <button
                                  className="button button-secondary"
                                  type="button"
                                  disabled={savingRequirementId === requirement.id}
                                  onClick={() => setEditingRequirementId(null)}
                                >
                                  Cancel
                                </button>
                              </div>
                            </div>
                          ) : (
                            <div className="requirement-actions">
                              <button
                                className="button button-secondary"
                                type="button"
                                onClick={() => {
                                  setEditDraft(
                                    requirement.reviewed_wording ?? requirement.original_wording,
                                  );
                                  setEditingRequirementId(requirement.id);
                                }}
                              >
                                Edit
                              </button>
                              <button
                                className="button button-primary"
                                type="button"
                                disabled={savingRequirementId === requirement.id}
                                onClick={() =>
                                  void handleReviewRequirement(requirement, "approved")
                                }
                              >
                                Approve
                              </button>
                              <button
                                className="button button-secondary"
                                type="button"
                                disabled={savingRequirementId === requirement.id}
                                onClick={() =>
                                  void handleReviewRequirement(requirement, "rejected")
                                }
                              >
                                Reject
                              </button>
                            </div>
                          )
                        ) : (
                          <p className="candidate-label">
                            {requirement.review_status === "approved"
                              ? "Verified requirement"
                              : "Rejected — excluded from verified requirements"}
                          </p>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
                  <div className="tender-step-footer">
                    <button
                      className="button button-secondary"
                      type="button"
                      onClick={() => setActiveStep(2)}
                    >
                      Continue to Step 2: Corrigenda →
                    </button>
                  </div>
                </div>
              )}

              {activeStep === 2 && (
                <section id="tender-step-2" className="tender-substep" aria-labelledby="corrigenda-step-title">
                  <div className="tender-substep-heading"><span>Step 2</span><h3 id="corrigenda-step-title">Corrigenda</h3></div>
                  <p className="workspace-note">Add revisions in sequence. Every proposed change stays pending until you approve it.</p>
                  {originalDocument?.extraction_status === "completed" ? (
                    <CorrigendumWorkspace companyId={companyId} tenderId={selectedTenderId} corrigenda={corrigenda} baselineRevision={String(corrigenda.length + 1)} onRefresh={refreshSelectedTender} />
                  ) : (
                    <p className="empty-state">Process and review the original clauses in Step 1 before adding a corrigendum.</p>
                  )}
                  <div className="tender-step-footer">
                    <button
                      className="button button-primary"
                      type="button"
                      onClick={() => setActiveStep(3)}
                    >
                      Continue to Step 3: Compliance check →
                    </button>
                  </div>
                </section>
              )}

              {activeStep === 3 && (
                <section id="tender-step-3" className="tender-substep" aria-labelledby="compliance-step-title">
                  <div className="tender-substep-heading"><span>Step 3</span><h3 id="compliance-step-title">Compliance check</h3></div>
                  {originalDocument?.extraction_status === "completed" ? (
                    <ComplianceWorkspace companyId={companyId} tenderId={selectedTenderId} />
                  ) : (
                    <p className="workspace-note">Process the original tender PDF in Step 1 before starting compliance assessment.</p>
                  )}
                </section>
              )}

              {activeStep === 4 && (
                <section id="tender-step-4" className="tender-substep" aria-labelledby="versions-step-title">
                  <div className="tender-substep-heading"><span>Step 4</span><h3 id="versions-step-title">Versions &amp; snapshots</h3></div>
                  {requirementHistory.length ? (
                    <ol className="tender-version-list">
                      {requirementHistory.map((change, index) => (
                        <li key={change.id}>
                          <span className="version-node">v{index + 2}</span>
                          <div>
                            <strong>{change.change_type === "added" ? "Requirement added" : change.change_type === "removed" ? "Requirement removed" : "Requirement amended"}</strong>
                            <p>{change.reviewed_wording ?? change.amended_wording ?? change.original_wording ?? change.source_wording}</p>
                            <small>{change.source_document} · Page {change.source_page} · {change.review_status === "approved" ? "Approved" : change.review_status === "rejected" ? "Rejected" : "Pending review"}</small>
                          </div>
                        </li>
                      ))}
                    </ol>
                  ) : (
                    <p className="empty-state">No revised versions yet. The original clauses remain your current baseline.</p>
                  )}
                </section>
              )}
            </>
          )}
        </section>
      </div>
    </section>
  );
}

function statusLabel(status: TenderDocument["extraction_status"]): string {
  switch (status) {
    case "pending":
      return "Queued";
    case "processing":
      return "Processing";
    case "completed":
      return "Processed — review";
    case "needs_ocr":
      return "Unreadable after OCR";
    case "failed":
      return "Failed";
  }
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} bytes`;
  if (bytes < 1024 * 1024) return `${Math.ceil(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
