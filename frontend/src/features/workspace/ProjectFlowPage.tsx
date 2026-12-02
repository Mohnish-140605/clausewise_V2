interface ProjectFlowPageProps {
  companyName: string;
  onNavigate: (
    destination:
      | "dashboard"
      | "evidence"
      | "tenders"
      | "corrigendum"
      | "workflow-activity"
      | "company-profile",
  ) => void;
}

interface FlowStage {
  step: string;
  title: string;
  subtitle: string;
  icon: string;
  whatToUpload: string;
  outcome: string;
  actionLabel: string;
  destination:
    | "dashboard"
    | "evidence"
    | "tenders"
    | "corrigendum"
    | "workflow-activity"
    | "company-profile";
}

const FLOW_STAGES: FlowStage[] = [
  {
    step: "01",
    title: "Select or Register One Company",
    subtitle: "One legal entity per workspace",
    icon: "apartment",
    whatToUpload: "Company name, industry, registration number, and website.",
    outcome: "Isolates all tenders, evidence, and compliance reports under one company.",
    actionLabel: "Open Company Profile",
    destination: "company-profile",
  },
  {
    step: "02",
    title: "Build Company Evidence Vault",
    subtitle: "Upload your company's supporting PDFs",
    icon: "folder_shared",
    whatToUpload:
      "Annual Reports, audited Balance Sheets & P&L, CA Turnover/Net Worth certificates, Work Completion certs, ISO 9001/14001, MoA/AoA, PAN, GST.",
    outcome:
      "AI extracts financial, experience, and certification facts with page citations. Review & Approve them.",
    actionLabel: "Go to Company Evidence",
    destination: "evidence",
  },
  {
    step: "03",
    title: "Create Tender & Upload Original NIT",
    subtitle: "Extract baseline tender clauses",
    icon: "description",
    whatToUpload: "Client-issued Notice Inviting Tender (NIT) / RFP PDF.",
    outcome:
      "AI extracts eligibility, financial, experience, certificate, and deadline requirements. Review & Approve baseline clauses.",
    actionLabel: "Go to Company Tenders",
    destination: "tenders",
  },
  {
    step: "04",
    title: "Apply Corrigenda in Sequence",
    subtitle: "Track every amendment & version",
    icon: "compare_arrows",
    whatToUpload: "Official Corrigendum / Addendum PDFs (#1, #2, ...) after approving baseline clauses.",
    outcome:
      "Detects added, modified, or removed requirements against the latest approved version.",
    actionLabel: "Open Corrigendum Analysis",
    destination: "corrigendum",
  },
  {
    step: "05",
    title: "Run Compliance Check",
    subtitle: "Match evidence against tender rules",
    icon: "rule",
    whatToUpload: "No new upload — uses your approved tender requirements + approved company evidence.",
    outcome:
      "Produces a clause-by-clause compliance matrix (Compliant, Partial, Non-Compliant, Missing Evidence) with source citations.",
    actionLabel: "Open Tenders & Compliance",
    destination: "tenders",
  },
  {
    step: "06",
    title: "Monitor Progress, Cancel & Audit",
    subtitle: "Full visibility on background AI jobs",
    icon: "timeline",
    whatToUpload: "Track live % progress on every upload card, or Cancel/Retry any job at any time.",
    outcome: "Full audit trail of agent runs, human approvals, and workflow state.",
    actionLabel: "View Workflow Activity",
    destination: "workflow-activity",
  },
];

export default function ProjectFlowPage({ companyName, onNavigate }: ProjectFlowPageProps) {
  return (
    <section className="cw-flow-page" aria-labelledby="project-flow-title">
      <header className="cw-card cw-flow-hero">
        <div className="cw-flow-hero-copy">
          <p className="eyebrow">How to use ClauseWise</p>
          <h1 id="project-flow-title">End-to-End Tender Compliance Flow</h1>
          <p className="lede">
            Follow these six stages in order for <strong>{companyName}</strong> to go from raw
            company documents and government NIT PDFs to a human-verified compliance decision.
          </p>
        </div>
        <div className="cw-flow-hero-actions">
          <button
            type="button"
            className="button"
            onClick={() => onNavigate("evidence")}
          >
            Start at Evidence Vault
          </button>
          <button
            type="button"
            className="button button-secondary"
            onClick={() => onNavigate("tenders")}
          >
            Open Tenders
          </button>
        </div>
      </header>

      <div className="cw-flow-pipeline" aria-label="6-step project workflow">
        {FLOW_STAGES.map((stage, idx) => (
          <article className="cw-card cw-flow-step-card" key={stage.step}>
            <div className="cw-flow-step-top">
              <span className="cw-flow-step-num">Step {stage.step}</span>
              <span className="material-symbols-outlined cw-flow-step-icon" aria-hidden="true">
                {stage.icon}
              </span>
            </div>
            <h2>{stage.title}</h2>
            <p className="cw-flow-step-subtitle">{stage.subtitle}</p>
            <div className="cw-flow-step-detail">
              <strong>Input:</strong> {stage.whatToUpload}
            </div>
            <div className="cw-flow-step-detail">
              <strong>Result:</strong> {stage.outcome}
            </div>
            <div className="cw-flow-step-footer">
              <button
                type="button"
                className="button button-secondary"
                onClick={() => onNavigate(stage.destination)}
              >
                {stage.actionLabel}
              </button>
              {idx < FLOW_STAGES.length - 1 && (
                <span className="cw-flow-next-hint" aria-hidden="true">
                  Next → {FLOW_STAGES[idx + 1].step}
                </span>
              )}
            </div>
          </article>
        ))}
      </div>

      <div className="cw-flow-rules-grid">
        <article className="cw-card cw-flow-rule-card">
          <h3>PDF Upload Rules</h3>
          <ul>
            <li>
              <strong>Searchable PDFs only:</strong> Text must be selectable. Scanned image-only
              PDFs are flagged as <code>Needs OCR</code>.
            </li>
            <li>
              <strong>Size &amp; page limits:</strong> Up to <strong>25 MiB</strong> and{" "}
              <strong>500 pages</strong> per file.
            </li>
            <li>
              <strong>Live progress &amp; Cancel:</strong> Large PDFs process in 15-page AI batches
              with live % progress and a <strong>Cancel</strong> button on every upload card.
            </li>
          </ul>
        </article>

        <article className="cw-card cw-flow-rule-card">
          <h3>Golden Rules for Accurate Results</h3>
          <ul>
            <li>
              <strong>One company per Evidence Vault:</strong> Never mix Annual Reports or
              certificates from two different companies in the same workspace.
            </li>
            <li>
              <strong>Approve before advancing:</strong> Always review and <strong>Approve</strong>{" "}
              extracted evidence and original tender clauses before running Corrigenda or Compliance.
            </li>
            <li>
              <strong>Zero hallucination guard:</strong> Every AI candidate is source-matched to an
              exact PDF page excerpt—human review confirms final eligibility.
            </li>
          </ul>
        </article>
      </div>
    </section>
  );
}
