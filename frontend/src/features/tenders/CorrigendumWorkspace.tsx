import { useEffect, useMemo, useState } from "react";

import { DocumentProcessingProgress } from "../../components/DocumentProcessingProgress";

import {
  deleteTenderDocument,
  createCorrigendumCorrection,
  editCorrigendumChange,
  listCorrigendumChanges,
  listLatestTenderRequirements,
  listRequirementHistory,
  retryCorrigendumAnalysis,
  reviewCorrigendumChange,
  uploadCorrigendum,
} from "../../api/tenders";
import type {
  LatestTenderRequirement,
  TenderDocument,
  CreateTenderRequirementCorrectionInput,
  TenderRequirementChange,
  TenderRequirementDecision,
} from "../../api/tenders";

interface CorrigendumWorkspaceProps {
  companyId: string;
  tenderId: string;
  corrigenda: TenderDocument[];
  baselineRevision: string;
  onRefresh: () => Promise<void>;
}

export default function CorrigendumWorkspace({
  companyId,
  tenderId,
  corrigenda,
  baselineRevision,
  onRefresh,
}: CorrigendumWorkspaceProps) {
  const [selectedDocumentId, setSelectedDocumentId] = useState("");
  const [changes, setChanges] = useState<TenderRequirementChange[]>([]);
  const [history, setHistory] = useState<TenderRequirementChange[]>([]);
  const [latestRequirements, setLatestRequirements] = useState<LatestTenderRequirement[]>([]);
  const [editingChangeId, setEditingChangeId] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState("");
  const [savingChangeId, setSavingChangeId] = useState<string | null>(null);
  const [correctionTargetId, setCorrectionTargetId] = useState<string | null>(null);
  const [correctionCategory, setCorrectionCategory] =
    useState<CreateTenderRequirementCorrectionInput["category"]>("eligibility");
  const [correctionType, setCorrectionType] =
    useState<CreateTenderRequirementCorrectionInput["change_type"]>("added");
  const [correctionWording, setCorrectionWording] = useState("");
  const [correctionSourceWording, setCorrectionSourceWording] = useState("");
  const [correctionSourcePage, setCorrectionSourcePage] = useState("1");
  const [isUploading, setIsUploading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  useEffect(() => {
    setSelectedDocumentId((current) =>
      corrigenda.some((document) => document.id === current)
        ? current
        : (corrigenda.at(-1)?.id ?? ""),
    );
  }, [corrigenda]);

  useEffect(() => {
    let active = true;
    Promise.all([
      listLatestTenderRequirements(companyId, tenderId),
      listRequirementHistory(companyId, tenderId),
    ])
      .then(([latest, loadedHistory]) => {
        if (!active) return;
        setLatestRequirements(latest);
        setHistory(loadedHistory);
      })
      .catch((reason: unknown) => {
        if (!active) return;
        setError(reason instanceof Error ? reason.message : "Could not load requirement history.");
      });
    return () => {
      active = false;
    };
  }, [baselineRevision, companyId, tenderId]);

  const selectedDocument = useMemo(
    () => corrigenda.find((document) => document.id === selectedDocumentId),
    [corrigenda, selectedDocumentId],
  );

  useEffect(() => {
    let active = true;
    if (!selectedDocument || selectedDocument.extraction_status !== "completed") {
      setChanges([]);
      return () => {
        active = false;
      };
    }
    listCorrigendumChanges(companyId, tenderId, selectedDocument.id)
      .then((loaded) => {
        if (active) setChanges(loaded);
      })
      .catch((reason: unknown) => {
        if (active) {
          setError(reason instanceof Error ? reason.message : "Could not load corrigendum changes.");
        }
      });
    return () => {
      active = false;
    };
  }, [
    companyId,
    tenderId,
    selectedDocument?.id,
    selectedDocument?.extraction_status,
    selectedDocument?.latest_analysis?.id,
  ]);

  async function refreshVersionViews() {
    const [latest, loadedHistory] = await Promise.all([
      listLatestTenderRequirements(companyId, tenderId),
      listRequirementHistory(companyId, tenderId),
    ]);
    setLatestRequirements(latest);
    setHistory(loadedHistory);
  }

  async function handleUpload(file: File | undefined) {
    if (!file) return;
    setIsUploading(true);
    setError("");
    setSuccess("");
    try {
      const uploaded = await uploadCorrigendum(companyId, tenderId, file);
      setSelectedDocumentId(uploaded.id);
      await onRefresh();
      setSuccess(`Corrigendum #${uploaded.sequence_number} uploaded for processing.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not upload the corrigendum.");
    } finally {
      setIsUploading(false);
    }
  }

  async function handleRetry(documentId: string) {
    setError("");
    setSuccess("");
    try {
      await retryCorrigendumAnalysis(companyId, tenderId, documentId);
      await onRefresh();
      setSuccess("Corrigendum analysis retry started.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not retry corrigendum analysis.");
    }
  }

  async function handleCancel(documentId: string) {
    setError("");
    setSuccess("");
    try {
      await deleteTenderDocument(companyId, tenderId, documentId);
      await onRefresh();
      setSuccess("Corrigendum cancelled and removed from the tender.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not remove the corrigendum.");
    }
  }

  async function handleSaveEdit(change: TenderRequirementChange) {
    setSavingChangeId(change.id);
    setError("");
    setSuccess("");
    try {
      const updated = await editCorrigendumChange(
        companyId,
        tenderId,
        change.corrigendum_document_id,
        change.id,
        editDraft,
      );
      setChanges((current) => current.map((item) => item.id === updated.id ? updated : item));
      setHistory((current) => current.map((item) => item.id === updated.id ? updated : item));
      setEditingChangeId(null);
      setSuccess("Change wording saved. Approve it to update the latest requirements.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save change wording.");
    } finally {
      setSavingChangeId(null);
    }
  }

  async function handleReview(
    change: TenderRequirementChange,
    decision: TenderRequirementDecision,
  ) {
    setSavingChangeId(change.id);
    setError("");
    setSuccess("");
    try {
      const updated = await reviewCorrigendumChange(
        companyId,
        tenderId,
        change.corrigendum_document_id,
        change.id,
        decision,
      );
      setChanges((current) => current.map((item) => item.id === updated.id ? updated : item));
      setHistory((current) => current.map((item) => item.id === updated.id ? updated : item));
      await refreshVersionViews();
      await onRefresh();
      setSuccess(
        decision === "approved"
          ? "Change approved and applied to the latest requirement set."
          : "Change rejected; latest requirements were not changed.",
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save the change decision.");
    } finally {
      setSavingChangeId(null);
    }
  }

  async function handleCreateCorrection(change: TenderRequirementChange) {
    const sourcePage = Number(correctionSourcePage);
    if (!Number.isInteger(sourcePage) || sourcePage < 1) {
      setError("Enter a valid corrigendum source page.");
      return;
    }
    setSavingChangeId(change.id);
    setError("");
    setSuccess("");
    try {
      const corrected = await createCorrigendumCorrection(
        companyId,
        tenderId,
        change.corrigendum_document_id,
        change.id,
        {
          category: correctionCategory,
          change_type: correctionType,
          wording: correctionWording,
          source_wording: correctionSourceWording,
          source_page: sourcePage,
        },
      );
      setChanges((current) => [...current, corrected]);
      setHistory((current) => [...current, corrected]);
      setCorrectionTargetId(null);
      setCorrectionWording("");
      setCorrectionSourceWording("");
      await refreshVersionViews();
      await onRefresh();
      setSuccess(
        "Correction saved as a separate pending candidate. The existing approved change was not modified.",
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create the correction candidate.");
    } finally {
      setSavingChangeId(null);
    }
  }

  const unsupportedApprovedChangeCount = history.filter(
    (change) =>
      change.review_status === "approved" &&
      change.source_support_status === "insufficient",
  ).length;

  return (
    <section className="corrigendum-workspace" aria-labelledby="corrigendum-title">
      <div className="corrigendum-heading">
        <div>
          <h3 id="corrigendum-title">Corrigenda and requirement versions</h3>
          <p>Upload amendments in order. Resolve each earlier corrigendum before reviewing a later one.</p>
        </div>
      </div>

      {error && <p className="form-message form-error" role="alert">{error}</p>}
      {success && <p className="form-message form-success" role="status">{success}</p>}

      <div className="upload-card corrigendum-upload">
        <label className="field-label" htmlFor="corrigendum-pdf">
          Upload corrigendum or revised tender PDF
        </label>
        <input
          id="corrigendum-pdf"
          type="file"
          accept=".pdf,.docx,.xlsx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          disabled={isUploading}
          onChange={(event) => {
            void handleUpload(event.currentTarget.files?.[0]);
            event.currentTarget.value = "";
          }}
        />
        <p className="workspace-note">
          Upload one PDF at a time; verify its changes before adding the next corrigendum.
        </p>
        {isUploading && <p role="status">Uploading corrigendum…</p>}
      </div>

      <div className="corrigendum-grid">
        <section className="panel" aria-labelledby="corrigenda-list-title">
          <div className="panel-heading">
            <div className="panel-icon" aria-hidden="true">05</div>
            <div>
              <h4 id="corrigenda-list-title">Uploaded corrigenda</h4>
              <p>Chronological upload sequence</p>
            </div>
          </div>
          {corrigenda.length === 0 ? (
            <p className="empty-state">No corrigenda uploaded for this tender.</p>
          ) : (
            <ul className="tender-list">
              {corrigenda.map((document) => (
                <li key={document.id}>
                  <button
                    className={`tender-list-item${selectedDocumentId === document.id ? " is-selected" : ""}`}
                    type="button"
                    onClick={() => setSelectedDocumentId(document.id)}
                  >
                    <span className="tender-list-title">
                      Corrigendum #{document.sequence_number}: {document.original_filename}
                    </span>
                    <span className={`status-chip status-${document.extraction_status}`}>
                      {statusLabel(document.extraction_status)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="panel corrigendum-detail" aria-labelledby="corrigendum-detail-title">
          <div className="panel-heading">
            <div>
              <h4 id="corrigendum-detail-title">
                {selectedDocument
                  ? `Corrigendum #${selectedDocument.sequence_number}`
                  : "Corrigendum review"}
              </h4>
              {selectedDocument && <p>{selectedDocument.original_filename}</p>}
            </div>
          </div>
          {!selectedDocument ? (
            <p className="empty-state">Upload or select a corrigendum to review its changes.</p>
          ) : (
            <>
              <span className={`status-chip status-${selectedDocument.extraction_status}`}>
                {statusLabel(selectedDocument.extraction_status)}
              </span>
              {selectedDocument.extraction_status !== "completed" && (
                <DocumentProcessingProgress
                  status={selectedDocument.extraction_status}
                  progress={selectedDocument.progress}
                  onCancel={() => void handleCancel(selectedDocument.id)}
                  cancelLabel="Cancel and delete"
                />
              )}
              {selectedDocument.extraction_error && (
                <p className="form-message form-error" role="alert">
                  {selectedDocument.extraction_error}
                </p>
              )}
              {selectedDocument.extraction_status === "failed" && (
                <>
                  {latestRequirements.length === 0 && (
                    <p className="form-message form-error" role="alert">
                      Approve at least one original tender requirement before retrying this
                      corrigendum.
                    </p>
                  )}
                  <button
                    className="button button-secondary retry-button"
                    type="button"
                    disabled={latestRequirements.length === 0}
                    onClick={() => void handleRetry(selectedDocument.id)}
                  >
                    Retry processing
                  </button>
                </>
              )}
              {selectedDocument.latest_analysis?.findings.map((finding, index) => (
                <p className="analysis-finding" key={`${finding.category}-${index}`}>
                  <strong>{finding.category.replaceAll("_", " ")}:</strong> {finding.message}
                </p>
              ))}
              {selectedDocument.extraction_status === "pending" ||
              selectedDocument.extraction_status === "processing" ? (
                <p className="notice" role="status">Extracting and validating corrigendum changes…</p>
              ) : changes.length === 0 ? (
                <p className="empty-state">No supported changes were extracted. Review the PDF manually.</p>
              ) : (
                <ul className="requirement-list change-list">
                  {changes.map((change) => (
                    <li className="requirement-card" key={change.id}>
                      <div className="requirement-card-heading">
                        <span>{change.category.replaceAll("_", " ")}</span>
                        <span className={`review-status review-status-${change.review_status}`}>
                          {changeTypeLabel(change.change_type)} · {change.review_status}
                        </span>
                      </div>
                      <p className="change-source">
                        Original source: {change.original_source_document
                          ? `${change.original_source_document} · Page ${change.original_source_page}`
                          : "No prior requirement"}
                      </p>
                      <blockquote>
                        <strong>Original requirement:</strong>{" "}
                        {change.original_wording ?? "No existing requirement (addition)"}
                      </blockquote>
                      {change.change_type !== "removed" && (
                        <blockquote>
                          <strong>Amended requirement:</strong>{" "}
                          {change.reviewed_wording ?? change.amended_wording}
                        </blockquote>
                      )}
                      {change.reviewed_wording && change.change_type === "removed" && (
                        <blockquote>
                          <strong>Edited review wording:</strong> {change.reviewed_wording}
                        </blockquote>
                      )}
                      <p className="change-source">
                        Corrigendum source: {change.source_document} · Page {change.source_page}
                      </p>
                      <blockquote>
                        <strong>Corrigendum evidence:</strong> {change.source_wording}
                      </blockquote>
                      {change.source_support_status === "insufficient" && (
                        <p className="form-message form-error" role="alert">
                          Amended wording contains text not supported by this cited evidence.
                          This historical approval is excluded from the latest requirement set.
                        </p>
                      )}
                      {change.review_status === "pending" ? (
                        editingChangeId === change.id ? (
                          <div className="requirement-edit">
                            <label className="field-label" htmlFor={`change-edit-${change.id}`}>
                              {change.change_type === "removed"
                                ? "Edit removal interpretation"
                                : "Edit proposed requirement"}
                            </label>
                            <textarea
                              id={`change-edit-${change.id}`}
                              value={editDraft}
                              maxLength={10_000}
                              onChange={(event) => setEditDraft(event.target.value)}
                            />
                            <div className="requirement-actions">
                              <button
                                className="button button-primary"
                                type="button"
                                disabled={savingChangeId === change.id || !editDraft.trim()}
                                onClick={() => void handleSaveEdit(change)}
                              >
                                {savingChangeId === change.id ? "Saving…" : "Save edit"}
                              </button>
                              <button
                                className="button button-secondary"
                                type="button"
                                disabled={savingChangeId === change.id}
                                onClick={() => setEditingChangeId(null)}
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
                                  change.reviewed_wording ??
                                    change.amended_wording ??
                                    change.source_wording,
                                );
                                setEditingChangeId(change.id);
                              }}
                            >
                              Edit
                            </button>
                            <button
                              className="button button-primary"
                              type="button"
                              disabled={savingChangeId === change.id}
                              onClick={() => void handleReview(change, "approved")}
                            >
                              Approve
                            </button>
                            <button
                              className="button button-secondary"
                              type="button"
                              disabled={savingChangeId === change.id}
                              onClick={() => void handleReview(change, "rejected")}
                            >
                              Reject
                            </button>
                          </div>
                        )
                      ) : (
                        <p className="candidate-label">
                          {change.correction_of_change_id
                            ? `Correction proposal for change ${change.correction_of_change_id}`
                            : change.review_status === "approved" &&
                                change.source_support_status === "insufficient"
                              ? "Historical approval retained; unsupported wording is excluded"
                              : change.review_status === "approved"
                                ? "Verified change applied to requirement history"
                            : "Rejected — latest requirements unchanged"}
                        </p>
                      )}
                      {change.review_status === "approved" &&
                        change.source_support_status === "insufficient" && (
                          correctionTargetId === change.id ? (
                            <div className="requirement-edit">
                              <p className="workspace-note">
                                Create one independently assessable clause at a time. The exact
                                wording must match the cited corrigendum page; this creates a new
                                pending record and preserves this approval unchanged.
                              </p>
                              <label className="field-label" htmlFor={`correction-category-${change.id}`}>
                                Requirement category
                              </label>
                              <select
                                id={`correction-category-${change.id}`}
                                value={correctionCategory}
                                onChange={(event) =>
                                  setCorrectionCategory(
                                    event.target.value as CreateTenderRequirementCorrectionInput["category"],
                                  )
                                }
                              >
                                <option value="eligibility">Eligibility</option>
                                <option value="financial">Financial</option>
                                <option value="technical">Technical</option>
                                <option value="experience">Experience</option>
                                <option value="certificate">Certificate</option>
                                <option value="supporting_document">Supporting document</option>
                                <option value="deadline">Deadline</option>
                              </select>
                              <label className="field-label" htmlFor={`correction-type-${change.id}`}>
                                Correction type
                              </label>
                              <select
                                id={`correction-type-${change.id}`}
                                value={correctionType}
                                onChange={(event) =>
                                  setCorrectionType(
                                    event.target.value as CreateTenderRequirementCorrectionInput["change_type"],
                                  )
                                }
                              >
                                <option value="added">Added independent requirement</option>
                                <option value="modified">Modified current requirement</option>
                              </select>
                              <label className="field-label" htmlFor={`correction-wording-${change.id}`}>
                                Exact requirement wording
                              </label>
                              <textarea
                                id={`correction-wording-${change.id}`}
                                value={correctionWording}
                                maxLength={10_000}
                                onChange={(event) => setCorrectionWording(event.target.value)}
                              />
                              <label className="field-label" htmlFor={`correction-source-${change.id}`}>
                                Exact source wording
                              </label>
                              <textarea
                                id={`correction-source-${change.id}`}
                                value={correctionSourceWording}
                                maxLength={10_000}
                                onChange={(event) =>
                                  setCorrectionSourceWording(event.target.value)
                                }
                              />
                              <label className="field-label" htmlFor={`correction-page-${change.id}`}>
                                Corrigendum source page
                              </label>
                              <input
                                id={`correction-page-${change.id}`}
                                type="number"
                                min="1"
                                value={correctionSourcePage}
                                onChange={(event) => setCorrectionSourcePage(event.target.value)}
                              />
                              <div className="requirement-actions">
                                <button
                                  className="button button-primary"
                                  type="button"
                                  disabled={
                                    savingChangeId === change.id ||
                                    !correctionWording.trim() ||
                                    !correctionSourceWording.trim()
                                  }
                                  onClick={() => void handleCreateCorrection(change)}
                                >
                                  {savingChangeId === change.id
                                    ? "Saving…"
                                    : "Create pending correction"}
                                </button>
                                <button
                                  className="button button-secondary"
                                  type="button"
                                  disabled={savingChangeId === change.id}
                                  onClick={() => setCorrectionTargetId(null)}
                                >
                                  Cancel
                                </button>
                              </div>
                            </div>
                          ) : (
                            <button
                              className="button button-secondary"
                              type="button"
                              onClick={() => {
                                setCorrectionCategory(
                                  change.category as CreateTenderRequirementCorrectionInput["category"],
                                );
                                setCorrectionType(
                                  change.change_type === "modified" ? "modified" : "added",
                                );
                                setCorrectionSourcePage(String(change.source_page));
                                setCorrectionTargetId(change.id);
                              }}
                            >
                              Propose correction
                            </button>
                          )
                        )}
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </section>
      </div>

      <section className="panel version-panel" aria-labelledby="latest-requirements-title">
        <div className="panel-heading">
          <div>
            <h4 id="latest-requirements-title">Latest approved requirements</h4>
            <p>Only approved changes with source-supported wording affect this version set.</p>
          </div>
        </div>
        {unsupportedApprovedChangeCount > 0 && (
          <p className="form-message form-error" role="status">
            {unsupportedApprovedChangeCount} unsupported historical approval
            {unsupportedApprovedChangeCount === 1 ? " is" : "s are"} retained in history but
            excluded from the latest requirements. Propose individually sourced corrections
            above for human review.
          </p>
        )}
        {latestRequirements.length === 0 ? (
          <p className="empty-state">Approve original tender requirements to establish the current set.</p>
        ) : (
          <ul className="requirement-list">
            {latestRequirements.map((requirement) => (
              <li className="requirement-card" key={requirement.lineage_id}>
                <div className="requirement-card-heading">
                  <span>{requirement.category.replaceAll("_", " ")}</span>
                  <span className="source-reference">Version {requirement.version_number}</span>
                </div>
                <blockquote>{requirement.wording}</blockquote>
                <p className="change-source">
                  Source: {requirement.source_document} · Page {requirement.source_page}
                </p>
                {requirement.source_support_status === "insufficient" && (
                  <p className="form-message form-error" role="alert">
                    This approved wording extends beyond its cited source passage and requires
                    human review before compliance assessment.
                  </p>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="panel version-panel" aria-labelledby="requirement-history-title">
        <div className="panel-heading">
          <div>
            <h4 id="requirement-history-title">Requirement version history</h4>
            <p>All detected changes are retained in corrigendum sequence order.</p>
          </div>
        </div>
        {history.length === 0 ? (
          <p className="empty-state">No corrigendum change history yet.</p>
        ) : (
          <ul className="version-history-list">
            {[...history]
              .sort(
                (first, second) =>
                  first.corrigendum_sequence - second.corrigendum_sequence ||
                  Date.parse(first.created_at) - Date.parse(second.created_at) ||
                  first.id.localeCompare(second.id),
              )
              .map((change) => (
                <li className="version-history-item" key={change.id}>
                  <span>
                    Corrigendum #{change.corrigendum_sequence} ·{" "}
                    {change.category.replaceAll("_", " ")} ·{" "}
                    {changeTypeLabel(change.change_type)} · {change.review_status}
                    {change.correction_of_change_id ? " · correction" : ""}
                  </span>
                  <p>
                    {change.original_wording ?? "No prior requirement"}
                    {change.amended_wording
                      ? ` → ${change.reviewed_wording ?? change.amended_wording}`
                      : ""}
                  </p>
                  <small>
                    {change.original_source_document
                      ? `${change.original_source_document} p. ${change.original_source_page} → `
                      : ""}
                    {change.source_document} p. {change.source_page}
                  </small>
                </li>
              ))}
          </ul>
        )}
      </section>
    </section>
  );
}

function changeTypeLabel(changeType: TenderRequirementChange["change_type"]): string {
  switch (changeType) {
    case "added":
      return "Added";
    case "modified":
      return "Modified";
    case "removed":
      return "Deleted";
  }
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
