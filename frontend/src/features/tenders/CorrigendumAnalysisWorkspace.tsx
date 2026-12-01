import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  listCorrigenda,
  listLatestTenderRequirements,
  listTenderDocuments,
  listTenderRequirements,
  listTenders,
} from "../../api/tenders";
import type {
  LatestTenderRequirement,
  Tender,
  TenderDocument,
  TenderRequirement,
} from "../../api/tenders";
import ComplianceWorkspace from "./ComplianceWorkspace";
import CorrigendumWorkspace from "./CorrigendumWorkspace";

interface CorrigendumAnalysisWorkspaceProps {
  companyId: string;
  onNavigateToTenders: () => void;
}

export default function CorrigendumAnalysisWorkspace({
  companyId,
  onNavigateToTenders,
}: CorrigendumAnalysisWorkspaceProps) {
  const [tenders, setTenders] = useState<Tender[]>([]);
  const [selectedTenderId, setSelectedTenderId] = useState("");
  const [documents, setDocuments] = useState<TenderDocument[]>([]);
  const [corrigenda, setCorrigenda] = useState<TenderDocument[]>([]);
  const [requirements, setRequirements] = useState<TenderRequirement[]>([]);
  const [latestRequirements, setLatestRequirements] = useState<LatestTenderRequirement[]>([]);
  const [isLoadingTenders, setIsLoadingTenders] = useState(true);
  const [isLoadingTender, setIsLoadingTender] = useState(false);
  const [error, setError] = useState("");
  const tenderRequestId = useRef(0);

  useEffect(() => {
    let active = true;
    setIsLoadingTenders(true);
    setError("");
    setSelectedTenderId("");
    setDocuments([]);
    setCorrigenda([]);
    setRequirements([]);
    setLatestRequirements([]);
    listTenders(companyId)
      .then((loaded) => {
        if (!active) return;
        setTenders(loaded);
        setSelectedTenderId((current) =>
          loaded.some((tender) => tender.id === current)
            ? current
            : (loaded[0]?.id ?? ""),
        );
      })
      .catch((reason: unknown) => {
        if (active) {
          setError(reason instanceof Error ? reason.message : "Could not load company tenders.");
        }
      })
      .finally(() => {
        if (active) setIsLoadingTenders(false);
      });
    return () => {
      active = false;
    };
  }, [companyId]);

  const refreshSelectedTender = useCallback(async () => {
    const requestId = ++tenderRequestId.current;
    if (!selectedTenderId) {
      setDocuments([]);
      setCorrigenda([]);
      setRequirements([]);
      setLatestRequirements([]);
      return;
    }
    setError("");
    try {
      const [loadedDocuments, loadedCorrigenda, loadedRequirements, loadedLatestRequirements] =
        await Promise.all([
          listTenderDocuments(companyId, selectedTenderId),
          listCorrigenda(companyId, selectedTenderId),
          listTenderRequirements(companyId, selectedTenderId),
          listLatestTenderRequirements(companyId, selectedTenderId),
        ]);
      if (requestId !== tenderRequestId.current) return;
      setDocuments(loadedDocuments);
      setCorrigenda(loadedCorrigenda);
      setRequirements(loadedRequirements);
      setLatestRequirements(loadedLatestRequirements);
    } catch (reason) {
      if (requestId !== tenderRequestId.current) return;
      setError(
        reason instanceof Error ? reason.message : "Could not load the selected tender.",
      );
    }
  }, [companyId, selectedTenderId]);

  useEffect(() => {
    let active = true;
    if (!selectedTenderId) {
      void refreshSelectedTender();
      setIsLoadingTender(false);
      return () => {
        active = false;
      };
    }
    setIsLoadingTender(true);
    void refreshSelectedTender().finally(() => {
      if (active) setIsLoadingTender(false);
    });
    return () => {
      active = false;
      tenderRequestId.current += 1;
    };
  }, [refreshSelectedTender]);

  const hasProcessingCorrigendum = corrigenda.some(
    (document) =>
      document.extraction_status === "pending" ||
      document.extraction_status === "processing",
  );

  useEffect(() => {
    if (!selectedTenderId || !hasProcessingCorrigendum) return;
    const timer = window.setTimeout(() => {
      void refreshSelectedTender();
    }, 1800);
    return () => window.clearTimeout(timer);
  }, [hasProcessingCorrigendum, refreshSelectedTender, selectedTenderId]);

  const selectedTender = tenders.find((tender) => tender.id === selectedTenderId);
  const originalDocument = documents.find((document) => document.document_kind === "original");
  const baselineRevision = useMemo(
    () =>
      requirements
        .map(
          (requirement) =>
            `${requirement.id}:${requirement.review_status}:${requirement.reviewed_at ?? ""}`,
        )
        .join("|"),
    [requirements],
  );

  return (
    <section className="corrigendum-analysis-page" aria-labelledby="corrigendum-analysis-title">
      <header className="corrigendum-analysis-heading">
        <div>
          <p className="eyebrow">Tender amendments</p>
          <h1 id="corrigendum-analysis-title">Corrigendum Analysis</h1>
          <p className="lede">
            Compare a tender revision with its approved baseline, then review each sourced change.
          </p>
        </div>
      </header>

      {error && <p className="form-message form-error" role="alert">{error}</p>}

      {isLoadingTenders ? (
        <p role="status" className="notice">Loading tenders…</p>
      ) : tenders.length === 0 ? (
        <div className="dashboard-guidance">
          <div>
            <strong>No tender available</strong>
            <p>Create a tender and upload its original PDF before analyzing a corrigendum.</p>
          </div>
          <button
            className="button button-primary dashboard-guidance-action"
            type="button"
            onClick={onNavigateToTenders}
          >
            Go to Company Tenders
          </button>
        </div>
      ) : (
        <>
          <div className="corrigendum-tender-selector">
            <label className="field-label" htmlFor="corrigendum-tender-select">
              Select an existing tender
            </label>
            <select
              id="corrigendum-tender-select"
              value={selectedTenderId}
              onChange={(event) => setSelectedTenderId(event.target.value)}
            >
              {tenders.map((tender) => (
                <option key={tender.id} value={tender.id}>
                  {tender.title}
                  {tender.tender_number ? ` · ${tender.tender_number}` : ""}
                </option>
              ))}
            </select>
          </div>

          {isLoadingTender ? (
            <p role="status" className="notice">Loading tender documents and versions…</p>
          ) : !selectedTender ? (
            <p className="empty-state">Select a tender to continue.</p>
          ) : !originalDocument || originalDocument.extraction_status !== "completed" ? (
            <div className="dashboard-guidance">
              <div>
                <strong>Process the original tender first</strong>
                <p>
                  Upload and complete analysis of the original tender before adding revisions.
                </p>
              </div>
              <button
                className="button button-primary dashboard-guidance-action"
                type="button"
                onClick={onNavigateToTenders}
              >
                Go to Company Tenders
              </button>
            </div>
          ) : latestRequirements.length === 0 ? (
            <div className="dashboard-guidance">
              <div>
                <strong>Approve the original requirement baseline</strong>
                <p>
                  At least one approved, source-verified requirement is needed to compare a
                  corrigendum.
                </p>
              </div>
              <button
                className="button button-primary dashboard-guidance-action"
                type="button"
                onClick={onNavigateToTenders}
              >
                Review Original Requirements
              </button>
            </div>
          ) : (
            <>
              <CorrigendumWorkspace
                companyId={companyId}
                tenderId={selectedTender.id}
                corrigenda={corrigenda}
                baselineRevision={baselineRevision}
                onRefresh={refreshSelectedTender}
              />
              <ComplianceWorkspace
                companyId={companyId}
                tenderId={selectedTender.id}
              />
            </>
          )}
        </>
      )}
    </section>
  );
}
