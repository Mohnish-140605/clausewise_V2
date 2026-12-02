import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import AuthorizedPdfFrame from "../../components/AuthorizedPdfFrame";
import { DocumentProcessingProgress } from "../../components/DocumentProcessingProgress";
import {
  deleteCompanyDocument,
  companyDocumentFilePath,
  editCompanyEvidence,
  listCompanyDocuments,
  listCompanyEvidence,
  retryCompanyDocument,
  reviewCompanyEvidence,
  uploadCompanyDocument,
} from "../../api/companyEvidence";
import type {
  CompanyDocument,
  CompanyEvidence,
  CompanyEvidenceCategory,
} from "../../api/companyEvidence";

const categoryLabels: Record<CompanyEvidenceCategory, string> = {
  eligibility: "Eligibility",
  financial: "Financial",
  experience: "Experience",
  technical: "Technical capability",
  certificate: "Certificates and certifications",
  supporting_document: "Supporting document",
  business_information: "Business information",
};

interface CompanyEvidenceWorkspaceProps {
  companyId: string;
}

export default function CompanyEvidenceWorkspace({
  companyId,
}: CompanyEvidenceWorkspaceProps) {
  const [documents, setDocuments] = useState<CompanyDocument[]>([]);
  const [evidence, setEvidence] = useState<CompanyEvidence[]>([]);
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isUploading, setIsUploading] = useState(false);
  const [busyEvidenceId, setBusyEvidenceId] = useState("");
  const [editingEvidenceId, setEditingEvidenceId] = useState("");
  const [editValue, setEditValue] = useState("");
  const [reloadVersion, setReloadVersion] = useState(0);
  const [loadError, setLoadError] = useState("");
  const [actionError, setActionError] = useState("");
  const [uploadError, setUploadError] = useState("");
  const [success, setSuccess] = useState("");
  const [sourcePages, setSourcePages] = useState<Record<string, number>>({});
  const [categoryFilter, setCategoryFilter] = useState<CompanyEvidenceCategory | "all">("all");

  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    setDocuments([]);
    setEvidence([]);
    setIsLoading(true);
    setLoadError("");

    async function refresh() {
      try {
        const [loadedDocuments, loadedEvidence] = await Promise.all([
          listCompanyDocuments(companyId),
          listCompanyEvidence(companyId),
        ]);
        if (!active) return;
        setDocuments(loadedDocuments);
        setEvidence(loadedEvidence);
        setLoadError("");
        setIsLoading(false);
        if (
          loadedDocuments.some(
            (document) =>
              document.extraction_status === "pending" ||
              document.extraction_status === "processing",
          )
        ) {
          timer = window.setTimeout(() => void refresh(), 1800);
        }
      } catch (reason) {
        if (!active) return;
        setIsLoading(false);
        setLoadError(
          reason instanceof Error ? reason.message : "Could not load company evidence.",
        );
      }
    }

    void refresh();
    return () => {
      active = false;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [companyId, reloadVersion]);

  async function handleUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selectedFiles.length === 0) return;
    const form = event.currentTarget;
    setIsUploading(true);
    setUploadError("");
    setSuccess("");
    const failures: string[] = [];
    let uploadedCount = 0;
    for (const file of selectedFiles) {
      try {
        await uploadCompanyDocument(companyId, file);
        uploadedCount += 1;
      } catch (reason) {
        failures.push(
          `${file.name}: ${
            reason instanceof Error ? reason.message : "Upload failed."
          }`,
        );
      }
    }
    setSelectedFiles([]);
    form.reset();
    if (uploadedCount > 0) {
      setSuccess(
        `${uploadedCount} document${uploadedCount === 1 ? "" : "s"} uploaded for evidence extraction.`,
      );
      setReloadVersion((version) => version + 1);
    }
    if (failures.length > 0) setUploadError(failures.join(" "));
    setIsUploading(false);
  }

  async function handleRetry(documentId: string) {
    setBusyEvidenceId(documentId);
    setActionError("");
    try {
      await retryCompanyDocument(companyId, documentId);
      setSuccess("Evidence extraction retry started.");
      setReloadVersion((version) => version + 1);
    } catch (reason) {
      setActionError(
        reason instanceof Error ? reason.message : "Could not retry evidence extraction.",
      );
    } finally {
      setBusyEvidenceId("");
    }
  }

  async function handleCancel(documentId: string) {
    setBusyEvidenceId(documentId);
    setActionError("");
    try {
      await deleteCompanyDocument(companyId, documentId);
      setDocuments((current) => current.filter((document) => document.id !== documentId));
      setEvidence((current) => current.filter((item) => item.document_id !== documentId));
      setSourcePages((current) => {
        const next = { ...current };
        delete next[documentId];
        return next;
      });
      setSuccess("Document cancelled and removed from the company workspace.");
      setReloadVersion((version) => version + 1);
    } catch (reason) {
      setActionError(
        reason instanceof Error ? reason.message : "Could not remove the document.",
      );
    } finally {
      setBusyEvidenceId("");
    }
  }

  async function handleSaveEdit(item: CompanyEvidence) {
    setBusyEvidenceId(item.id);
    setActionError("");
    try {
      const updated = await editCompanyEvidence(companyId, item.id, editValue);
      setEvidence((current) =>
        current.map((candidate) => (candidate.id === updated.id ? updated : candidate)),
      );
      setEditingEvidenceId("");
      setSuccess("Evidence wording saved. Review it before approval.");
    } catch (reason) {
      setActionError(
        reason instanceof Error ? reason.message : "Could not edit this evidence.",
      );
    } finally {
      setBusyEvidenceId("");
    }
  }

  async function handleReview(
    item: CompanyEvidence,
    decision: "approved" | "rejected",
  ) {
    setBusyEvidenceId(item.id);
    setActionError("");
    try {
      const updated = await reviewCompanyEvidence(companyId, item.id, decision);
      setEvidence((current) =>
        current.map((candidate) => (candidate.id === updated.id ? updated : candidate)),
      );
      setEditingEvidenceId("");
      setSuccess(
        decision === "approved"
          ? "Evidence approved and available as verified company evidence."
          : "Evidence rejected and excluded from verified company evidence.",
      );
    } catch (reason) {
      setActionError(
        reason instanceof Error ? reason.message : "Could not save the evidence review.",
      );
    } finally {
      setBusyEvidenceId("");
    }
  }

  const pendingCount = evidence.filter((item) => item.review_status === "pending").length;
  const approvedCount = evidence.filter((item) => item.review_status === "approved").length;
  const rejectedCount = evidence.filter((item) => item.review_status === "rejected").length;

  return (
    <section className="company-evidence-workspace" aria-labelledby="company-evidence-title">
      <div className="company-evidence-heading">
        <div>
          <p className="eyebrow">Company records</p>
          <h2 id="company-evidence-title">Company evidence</h2>
          <p className="lede">
            Upload business PDFs, inspect their cited extracts, and verify each item before use.
          </p>
        </div>
      </div>

      <section className="panel evidence-upload-panel" aria-labelledby="evidence-upload-title">
        <div className="panel-heading">
          <div className="panel-icon panel-icon-accent" aria-hidden="true">
            CE
          </div>
          <div>
            <h3 id="evidence-upload-title">Upload company documents</h3>
            <p>PDF only. Files are stored separately from tender documents.</p>
          </div>
        </div>
        <form onSubmit={handleUpload}>
          <label className="field-label" htmlFor="company-evidence-files">
            Company PDFs
          </label>
          <input
            id="company-evidence-files"
            type="file"
            accept=".pdf,.docx,.xlsx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            multiple
            onChange={(event) => setSelectedFiles(Array.from(event.currentTarget.files ?? []))}
          />
          {uploadError && <p className="form-message form-error" role="alert">{uploadError}</p>}
          {success && <p className="form-message form-success" role="status">{success}</p>}
          {actionError && <p className="form-message form-error" role="alert">{actionError}</p>}
          <button
            className="button button-primary"
            type="submit"
            disabled={isUploading || selectedFiles.length === 0}
          >
            {isUploading
              ? "Uploading…"
              : selectedFiles.length > 0
                ? `Upload ${selectedFiles.length} document${selectedFiles.length === 1 ? "" : "s"}`
                : "Upload documents"}
          </button>
        </form>
        <div className="evidence-summary" aria-label="Evidence review summary">
          <span>Documents <strong>{documents.length}</strong></span>
          <span>Pending <strong>{pendingCount}</strong></span>
          <span>Approved <strong>{approvedCount}</strong></span>
          <span>Rejected <strong>{rejectedCount}</strong></span>
        </div>
      </section>

      {loadError && (
        <div className="notice notice-error" role="alert">
          <span>{loadError}</span>
          <button
            className="button button-secondary"
            type="button"
            onClick={() => setReloadVersion((version) => version + 1)}
          >
            Try again
          </button>
        </div>
      )}

      <section className="company-document-list" aria-labelledby="company-document-list-title">
        <div className="evidence-list-heading">
          <h3 id="company-document-list-title">Company documents and extracted evidence</h3>
          <span>{evidence.length} evidence record{evidence.length === 1 ? "" : "s"}</span>
        </div>
        <nav className="evidence-category-tabs" aria-label="Filter evidence by category">
          <button type="button" aria-pressed={categoryFilter === "all"} onClick={() => setCategoryFilter("all")}>All</button>
          {Object.entries(categoryLabels).map(([category, label]) => (
            <button key={category} type="button" aria-pressed={categoryFilter === category} onClick={() => setCategoryFilter(category as CompanyEvidenceCategory)}>{label}</button>
          ))}
        </nav>
        {isLoading ? (
          <p className="notice" role="status">Loading company documents…</p>
        ) : documents.length === 0 ? (
          <p className="empty-state">No company documents uploaded yet.</p>
        ) : (
          <div className="company-document-cards">
            {documents.map((document) => {
              const documentEvidence = evidence.filter(
                (item) => item.document_id === document.id && (categoryFilter === "all" || item.category === categoryFilter),
              );
              return (
                <article className="company-document-card" key={document.id}>
                  <header className="company-document-header">
                    <div>
                      <strong>{document.original_filename}</strong>
                      <span>
                        {formatBytes(document.size_bytes)}
                        {document.page_count !== null && ` · ${document.page_count} pages`}
                      </span>
                    </div>
                    <span className={`status-chip status-${document.extraction_status}`}>
                      {formatStatus(document.extraction_status)}
                    </span>
                  </header>

                  {document.extraction_status !== "completed" && (
                    <DocumentProcessingProgress
                      status={document.extraction_status}
                      progress={document.progress}
                      onCancel={() => void handleCancel(document.id)}
                      isCancelling={busyEvidenceId === document.id}
                      cancelLabel="Cancel and delete"
                    />
                  )}

                  {document.extraction_error && (
                    <div className="notice notice-error evidence-document-error" role="alert">
                      <span>{document.extraction_error}</span>
                      {document.extraction_status === "failed" && (
                        <button
                          className="button button-secondary"
                          type="button"
                          disabled={busyEvidenceId === document.id}
                          onClick={() => void handleRetry(document.id)}
                        >
                          {busyEvidenceId === document.id ? "Retrying…" : "Retry extraction"}
                        </button>
                      )}
                    </div>
                  )}

                  <details className="company-source-view" open>
                    <summary>View original PDF alongside evidence</summary>
                    {document.content_type === "application/pdf" ? (
                      <AuthorizedPdfFrame
                        title={`Original PDF: ${document.original_filename}`}
                        path={companyDocumentFilePath(companyId, document.id)}
                        page={sourcePages[document.id]}
                      />
                    ) : (
                      <p className="workspace-note">
                        Text extracted directly from {document.original_filename}. Inline preview is available for PDF files.
                      </p>
                    )}
                  </details>

                  {documentEvidence.length === 0 ? (
                    document.extraction_status === "completed" ? (
                      <p className="empty-state">
                        No supported evidence was extracted. Review the source document manually.
                      </p>
                    ) : document.extraction_status === "needs_ocr" ? (
                      <p className="empty-state">
                        Local OCR could not read this PDF. Upload a clearer scan or a searchable PDF.
                      </p>
                    ) : (
                      <p className="notice" role="status">
                        Evidence candidates will appear here after processing.
                      </p>
                    )
                  ) : (
                    <ul className="company-evidence-list">
                      {documentEvidence.map((item) => (
                        <li className="company-evidence-card" key={item.id}>
                          <div className="evidence-card-heading">
                            <strong>{categoryLabels[item.category]}</strong>
                            <div>
                              <span className={`status-chip status-${item.extraction_status}`}>
                                {item.extraction_status === "explicit" ? "Explicit" : "Uncertain"}
                              </span>
                              <span className={`status-chip status-${item.review_status}`}>
                                {formatStatus(item.review_status)}
                              </span>
                            </div>
                          </div>
                          <p><strong>Extracted information:</strong> {item.extracted_value}</p>
                          {item.financial_year && (
                            <p><strong>Financial year:</strong> {item.financial_year}</p>
                          )}
                          {item.validity_period && (
                            <p><strong>Validity period:</strong> {item.validity_period}</p>
                          )}
                          <p className="evidence-source">
                            Source: {item.source_document} · Page {item.source_page}
                          </p>
                          <button className="evidence-source-link" type="button" onClick={() => setSourcePages((current) => ({ ...current, [document.id]: item.source_page }))}>View cited page →</button>
                          <blockquote>{item.source_wording}</blockquote>
                          {item.reviewed_value && (
                            <p><strong>Edited wording:</strong> {item.reviewed_value}</p>
                          )}
                          {item.review_status === "pending" && (
                            editingEvidenceId === item.id ? (
                              <div className="evidence-edit">
                                <label className="field-label" htmlFor={`evidence-edit-${item.id}`}>
                                  Edit extracted information
                                </label>
                                <textarea
                                  id={`evidence-edit-${item.id}`}
                                  value={editValue}
                                  onChange={(event) => setEditValue(event.target.value)}
                                />
                                <div className="review-actions">
                                  <button
                                    className="button button-primary"
                                    type="button"
                                    disabled={busyEvidenceId === item.id || !editValue.trim()}
                                    onClick={() => void handleSaveEdit(item)}
                                  >
                                    Save edit
                                  </button>
                                  <button
                                    className="button button-secondary"
                                    type="button"
                                    onClick={() => setEditingEvidenceId("")}
                                  >
                                    Cancel
                                  </button>
                                </div>
                              </div>
                            ) : (
                              <div className="review-actions">
                                <button
                                  className="button button-secondary"
                                  type="button"
                                  onClick={() => {
                                    setEditingEvidenceId(item.id);
                                    setEditValue(item.reviewed_value ?? item.extracted_value);
                                  }}
                                >
                                  Edit
                                </button>
                                <button
                                  className="button button-primary"
                                  type="button"
                                  disabled={busyEvidenceId === item.id}
                                  onClick={() => void handleReview(item, "approved")}
                                >
                                  Approve
                                </button>
                                <button
                                  className="button button-secondary"
                                  type="button"
                                  disabled={busyEvidenceId === item.id}
                                  onClick={() => void handleReview(item, "rejected")}
                                >
                                  Reject
                                </button>
                              </div>
                            )
                          )}
                          {item.review_status === "approved" && (
                            <p className="evidence-verified">
                              Verified company evidence: {item.effective_value}
                            </p>
                          )}
                          {item.review_status === "rejected" && (
                            <p className="evidence-rejected">
                              Rejected — excluded from verified company evidence.
                            </p>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </section>
    </section>
  );
}

function formatBytes(bytes: number): string {
  return bytes >= 1024 * 1024
    ? `${(bytes / (1024 * 1024)).toFixed(1)} MiB`
    : `${Math.max(1, Math.round(bytes / 1024))} KiB`;
}

function formatStatus(status: string): string {
  return status.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}
