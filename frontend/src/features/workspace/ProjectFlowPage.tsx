import { useState } from "react";
import type { KeyboardEvent } from "react";

type FlowDestination =
  | "dashboard"
  | "evidence"
  | "tenders"
  | "corrigendum"
  | "workflow-activity"
  | "company-profile";

interface ProjectFlowPageProps {
  companyName: string;
  onNavigate: (destination: FlowDestination) => void;
}

interface WalkthroughSlide {
  step: number;
  category: string;
  title: string;
  purpose: string;
  icon: string;
  whatToDo: string[];
  expectedOutcome: string;
  tip: string;
  ctaLabel: string;
  destination: FlowDestination;
}

const SLIDES: WalkthroughSlide[] = [
  {
    step: 1,
    category: "Workspace Setup",
    title: "Select or Register Your Company",
    purpose:
      "Every tender, evidence document, and compliance report is scoped to a single legal entity. Start by confirming or creating your active company workspace.",
    icon: "apartment",
    whatToDo: [
      "Open Company Profile from the sidebar or use the top workspace switcher.",
      "Enter your exact Company Name, Industry, Registration Number, and Website.",
      "Confirm the active company badge in the top bar before uploading any PDFs.",
    ],
    expectedOutcome:
      "All tenders, evidence documents, and compliance reports are cleanly isolated under the selected company.",
    tip: "Create separate company workspaces if you manage bids for multiple entities or sister companies.",
    ctaLabel: "Open Company Profile",
    destination: "company-profile",
  },
  {
    step: 2,
    category: "Evidence Vault",
    title: "Build Company Evidence Vault",
    purpose:
      "Upload your company's supporting PDFs once so ClauseWise can extract structured, page-cited facts ready to match against any tender.",
    icon: "folder_shared",
    whatToDo: [
      "Upload searchable PDFs (Annual Reports, Balance Sheets & P&L, CA Turnover/Net Worth certs, Work Completion certs, ISO 9001/14001, MoA/AoA, PAN, GST).",
      "Watch live extraction progress as AI identifies financial, experience, and certification facts.",
      "Review each extracted candidate against its PDF page excerpt and click Approve.",
    ],
    expectedOutcome:
      "A structured company evidence repository with verified facts and exact page-level citations.",
    tip: "Keep one company per Evidence Vault and always verify extracted values before approving.",
    ctaLabel: "Go to Company Evidence",
    destination: "evidence",
  },
  {
    step: 3,
    category: "Tender Baseline",
    title: "Create Tender and Upload Original NIT",
    purpose:
      "Create a tender record for the bid you are pursuing and upload the client-issued Notice Inviting Tender (NIT) or RFP to establish the baseline requirements.",
    icon: "description",
    whatToDo: [
      "Click Create Tender and enter the tender title, tender number, and procuring entity.",
      "Upload the original NIT/RFP PDF under Original clauses.",
      "Review extracted eligibility, financial, experience, certificate, and deadline clauses, then Approve.",
    ],
    expectedOutcome:
      "An approved baseline of source-cited tender requirements ready for amendments or compliance checks.",
    tip: "Always upload and approve the original NIT before processing any corrigenda.",
    ctaLabel: "Go to Company Tenders",
    destination: "tenders",
  },
  {
    step: 4,
    category: "Amendments & Versions",
    title: "Apply Corrigenda in Sequence",
    purpose:
      "Government tenders frequently issue corrigenda that alter dates, turnover thresholds, or required certificates. Process them in strict order to keep history accurate.",
    icon: "compare_arrows",
    whatToDo: [
      "Upload Corrigendum #1, #2, etc. in their official sequence order.",
      "Inspect AI-detected Added, Modified, and Removed clauses compared against the prior approved baseline.",
      "Approve each valid amendment to update the effective tender requirement version.",
    ],
    expectedOutcome:
      "An up-to-date tender requirement set with a complete, traceable version history.",
    tip: "Processing corrigenda in exact sequence (#1 before #2) preserves the true audit trail of changes.",
    ctaLabel: "Open Corrigendum Analysis",
    destination: "corrigendum",
  },
  {
    step: 5,
    category: "Compliance Engine",
    title: "Run Compliance Check",
    purpose:
      "Cross-verify your approved tender requirements (including approved corrigenda) against your approved Company Evidence Vault to surface readiness and gaps.",
    icon: "rule",
    whatToDo: [
      "Ensure both company evidence and tender requirements are Approved.",
      "Open the Compliance check tab inside your tender and run the Compliance Engine.",
      "Review every row's outcome (Compliant, Partial, Non-Compliant, or Missing Evidence) and verify its source citations.",
    ],
    expectedOutcome:
      "A source-backed compliance matrix identifying eligibility status, missing documents, and potential gaps.",
    tip: "AI-generated findings are decision support only—review source citations before finalizing any bid decision.",
    ctaLabel: "Open Tenders & Compliance",
    destination: "tenders",
  },
  {
    step: 6,
    category: "Monitoring & Audit",
    title: "Monitor Progress, Cancel and Audit",
    purpose:
      "Stay in full control of long-running PDF extractions, AI agent runs, human review actions, and historical workflow events.",
    icon: "timeline",
    whatToDo: [
      "Track live percentage and 4-step pipeline progress directly on any active upload card.",
      "Use Cancel on an active job if you uploaded the wrong file, or Retry if a job failed.",
      "Inspect Workflow Activity and the Agent Activity drawer for complete execution and approval logs.",
    ],
    expectedOutcome:
      "Complete operational visibility across background processing, human approvals, and audit history.",
    tip: "Large PDFs process in 15-page AI batches—you can navigate freely or cancel at any time.",
    ctaLabel: "View Workflow Activity",
    destination: "workflow-activity",
  },
];

function SlidePreview({ step, companyName }: { step: number; companyName: string }) {
  if (step === 1) {
    return (
      <div className="cw-preview-frame" aria-label="Company registration interface preview">
        <div className="cw-preview-chrome">
          <span className="cw-preview-dot" />
          <span className="cw-preview-dot" />
          <span className="cw-preview-dot" />
          <span className="cw-preview-url">ClauseWise · Company Profile</span>
        </div>
        <div className="cw-preview-body">
          <div className="cw-preview-head-row">
            <div>
              <span className="cw-preview-tag">Isolated Workspace</span>
              <h4>{companyName}</h4>
            </div>
            <span className="cw-preview-pill is-green">Active Entity</span>
          </div>
          <div className="cw-preview-form-grid">
            <div className="cw-preview-field">
              <span className="cw-preview-anno">1</span>
              <label>Company Name</label>
              <div className="cw-preview-input">{companyName}</div>
            </div>
            <div className="cw-preview-field">
              <span className="cw-preview-anno">2</span>
              <label>Industry</label>
              <div className="cw-preview-input">Civil &amp; Infrastructure EPC</div>
            </div>
            <div className="cw-preview-field">
              <span className="cw-preview-anno">3</span>
              <label>Registration Number</label>
              <div className="cw-preview-input">CIN-L45200TG1990PLC011146</div>
            </div>
            <div className="cw-preview-field">
              <span className="cw-preview-anno">4</span>
              <label>Website</label>
              <div className="cw-preview-input">https://company-portal.in</div>
            </div>
          </div>
          <div className="cw-preview-legend">
            <span><strong>1–4</strong> Scopes all Evidence, Tenders &amp; Reports to this entity</span>
          </div>
        </div>
      </div>
    );
  }

  if (step === 2) {
    const categories = [
      "Annual Reports",
      "Balance Sheets & P&L",
      "CA Turnover / Net Worth",
      "Work Completion Certs",
      "ISO 9001 / 14001",
      "MoA / AoA",
      "PAN",
      "GST",
    ];
    return (
      <div className="cw-preview-frame" aria-label="Company Evidence Vault preview">
        <div className="cw-preview-chrome">
          <span className="cw-preview-dot" />
          <span className="cw-preview-dot" />
          <span className="cw-preview-dot" />
          <span className="cw-preview-url">ClauseWise · Company Evidence</span>
        </div>
        <div className="cw-preview-body">
          <div className="cw-preview-chip-cloud">
            {categories.map((cat) => (
              <span key={cat} className="cw-preview-mini-chip">
                {cat}
              </span>
            ))}
          </div>
          <div className="cw-preview-progress-box">
            <div className="cw-preview-progress-top">
              <span>
                <span className="cw-preview-anno">1</span> Annual_Report_2025.pdf · AI analysis
              </span>
              <strong>68%</strong>
            </div>
            <div className="cw-preview-bar">
              <div className="cw-preview-bar-fill" style={{ width: "68%" }} />
            </div>
          </div>
          <div className="cw-preview-card-item">
            <div className="cw-preview-card-row">
              <strong>
                <span className="cw-preview-anno">2</span> Financial · Annual Turnover
              </strong>
              <span className="cw-preview-pill is-amber">Page 42 · Explicit</span>
            </div>
            <p>Revenue from Operations: Rs. 1,420.50 Cr (FY 2024–25)</p>
            <div className="cw-preview-btn-row">
              <span className="cw-preview-btn is-primary">
                <span className="cw-preview-anno">3</span> Approve
              </span>
              <span className="cw-preview-btn">Reject</span>
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (step === 3) {
    return (
      <div className="cw-preview-frame" aria-label="Tender creation and NIT upload preview">
        <div className="cw-preview-chrome">
          <span className="cw-preview-dot" />
          <span className="cw-preview-dot" />
          <span className="cw-preview-dot" />
          <span className="cw-preview-url">ClauseWise · Company Tenders</span>
        </div>
        <div className="cw-preview-body">
          <div className="cw-preview-card-item">
            <div className="cw-preview-card-row">
              <strong>
                <span className="cw-preview-anno">1</span> Construction of BPHU Building
              </strong>
              <span className="cw-preview-pill is-indigo">NIT No: PCO/BBSR/953/144</span>
            </div>
            <p>Original NIT PDF · 283 pages · Searchable text verified</p>
          </div>
          <div className="cw-preview-req-list">
            <div className="cw-preview-req-row">
              <span className="cw-preview-pill is-amber">
                <span className="cw-preview-anno">2</span> Financial
              </span>
              <span>Avg. Annual Turnover ≥ 50% of Rs. 54.53 Lakhs (Page 5)</span>
              <span className="cw-preview-pill is-green">Approved</span>
            </div>
            <div className="cw-preview-req-row">
              <span className="cw-preview-pill is-amber">Experience</span>
              <span>3 similar works of 40% value in last 7 years (Page 5)</span>
              <span className="cw-preview-pill is-green">Approved</span>
            </div>
            <div className="cw-preview-req-row">
              <span className="cw-preview-pill is-amber">Certificate</span>
              <span>Valid GST, PAN, PF &amp; CA Net Worth Certificate (Page 12)</span>
              <span className="cw-preview-pill is-indigo">Review</span>
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (step === 4) {
    return (
      <div className="cw-preview-frame" aria-label="Sequential corrigendum timeline preview">
        <div className="cw-preview-chrome">
          <span className="cw-preview-dot" />
          <span className="cw-preview-dot" />
          <span className="cw-preview-dot" />
          <span className="cw-preview-url">ClauseWise · Corrigendum Analysis</span>
        </div>
        <div className="cw-preview-body">
          <div className="cw-preview-timeline">
            <div className="cw-preview-tl-node is-done">
              <span>1</span> Original NIT (v1)
            </div>
            <span className="cw-preview-tl-arrow">→</span>
            <div className="cw-preview-tl-node is-done">
              <span>2</span> Corrigendum #1 (v2)
            </div>
            <span className="cw-preview-tl-arrow">→</span>
            <div className="cw-preview-tl-node is-active">
              <span>3</span> Corrigendum #2 (v3)
            </div>
          </div>
          <div className="cw-preview-req-list">
            <div className="cw-preview-req-row">
              <span className="cw-preview-pill is-amber">Modified</span>
              <span>Submission deadline extended from 14 Dec to 22 Dec</span>
            </div>
            <div className="cw-preview-req-row">
              <span className="cw-preview-pill is-green">Added</span>
              <span>Submit notarized Non-Blacklisting Affidavit (Annexure-A)</span>
            </div>
            <div className="cw-preview-req-row">
              <span className="cw-preview-pill is-red">Removed</span>
              <span>Site visit attendance certificate waived</span>
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (step === 5) {
    return (
      <div className="cw-preview-frame" aria-label="Compliance matrix preview">
        <div className="cw-preview-chrome">
          <span className="cw-preview-dot" />
          <span className="cw-preview-dot" />
          <span className="cw-preview-dot" />
          <span className="cw-preview-url">ClauseWise · Compliance Engine</span>
        </div>
        <div className="cw-preview-body">
          <div className="cw-preview-head-row">
            <span className="cw-preview-tag">Approved Evidence + Approved Clauses</span>
            <span className="cw-preview-pill is-indigo">Human Review Required</span>
          </div>
          <div className="cw-preview-matrix">
            <div className="cw-preview-matrix-row">
              <span>Avg. Turnover ≥ Rs. 27.27L</span>
              <span className="cw-preview-pill is-green">Compliant</span>
              <span className="cw-preview-cite">Annual Report p.42</span>
            </div>
            <div className="cw-preview-matrix-row">
              <span>ISO 9001:2015 Certificate</span>
              <span className="cw-preview-pill is-amber">Partial</span>
              <span className="cw-preview-cite">Verify expiry date</span>
            </div>
            <div className="cw-preview-matrix-row">
              <span>Similar Work ≥ 80%</span>
              <span className="cw-preview-pill is-red">Non-Compliant</span>
              <span className="cw-preview-cite">Value below threshold</span>
            </div>
            <div className="cw-preview-matrix-row">
              <span>CA Net Worth Certificate</span>
              <span className="cw-preview-pill is-slate">Missing Evidence</span>
              <span className="cw-preview-cite">Upload to Vault</span>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="cw-preview-frame" aria-label="Workflow monitoring and cancel controls preview">
      <div className="cw-preview-chrome">
        <span className="cw-preview-dot" />
        <span className="cw-preview-dot" />
        <span className="cw-preview-dot" />
        <span className="cw-preview-url">ClauseWise · Workflow Activity</span>
      </div>
      <div className="cw-preview-body">
        <div className="cw-preview-progress-box">
          <div className="cw-preview-progress-top">
            <span>
              <span className="cw-preview-anno">1</span> AI analysis (batch 3/6 · pages 31–45)
            </span>
            <div className="cw-preview-btn-row">
              <strong>45%</strong>
              <span className="cw-preview-btn is-danger">
                <span className="cw-preview-anno">2</span> Cancel
              </span>
            </div>
          </div>
          <div className="cw-preview-bar">
            <div className="cw-preview-bar-fill" style={{ width: "45%" }} />
          </div>
        </div>
        <div className="cw-preview-req-list">
          <div className="cw-preview-req-row">
            <span className="cw-preview-pill is-green">Audit</span>
            <span>CompanyEvidenceAgent completed · 14 candidates extracted</span>
          </div>
          <div className="cw-preview-req-row">
            <span className="cw-preview-pill is-indigo">Approval</span>
            <span>Reviewer approved 6 tender requirements · Version v2</span>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function ProjectFlowPage({ companyName, onNavigate }: ProjectFlowPageProps) {
  const [currentIndex, setCurrentIndex] = useState(0);
  const [isCompleted, setIsCompleted] = useState(false);

  const activeSlide = SLIDES[currentIndex];
  const progressPercent = isCompleted
    ? 100
    : Math.round(((currentIndex + 1) / SLIDES.length) * 100);

  function handleNext() {
    if (currentIndex < SLIDES.length - 1) {
      setCurrentIndex((prev) => prev + 1);
    } else {
      setIsCompleted(true);
    }
  }

  function handlePrev() {
    if (isCompleted) {
      setIsCompleted(false);
      setCurrentIndex(SLIDES.length - 1);
      return;
    }
    if (currentIndex > 0) {
      setCurrentIndex((prev) => prev - 1);
    }
  }

  function handleRestart() {
    setIsCompleted(false);
    setCurrentIndex(0);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLElement>) {
    if (event.target instanceof HTMLButtonElement || event.target instanceof HTMLAnchorElement) {
      return;
    }
    if (event.key === "ArrowRight") {
      event.preventDefault();
      if (!isCompleted) handleNext();
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      handlePrev();
    }
  }

  return (
    <section
      className="cw-walkthrough"
      aria-labelledby="walkthrough-title"
      onKeyDown={handleKeyDown}
    >
      {/* Top Bar */}
      <header className="cw-card cw-walkthrough-topbar">
        <div className="cw-walkthrough-heading">
          <p className="eyebrow">Interactive Onboarding · {companyName}</p>
          <h1 id="walkthrough-title">How to Use ClauseWise</h1>
          <p className="lede">
            Your step-by-step guide to completing an end-to-end tender compliance workflow.
          </p>
        </div>

        <div className="cw-walkthrough-top-controls">
          <div className="cw-walkthrough-progress-meta">
            <span>Tutorial Progress</span>
            <strong>{progressPercent}%</strong>
          </div>
          <div
            className="cw-walkthrough-progress-track"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progressPercent}
            aria-label="Overall tutorial progress"
          >
            <div
              className="cw-walkthrough-progress-fill"
              style={{ width: `${progressPercent}%` }}
            />
          </div>
          <div className="cw-walkthrough-top-buttons">
            <button
              type="button"
              className="button button-secondary"
              onClick={handleRestart}
            >
              Restart Walkthrough
            </button>
            <button
              type="button"
              className="button button-secondary"
              onClick={() => onNavigate("dashboard")}
            >
              Skip Tutorial
            </button>
          </div>
        </div>
      </header>

      {/* Interactive 6-Step Navigator */}
      <nav className="cw-walkthrough-stepper" aria-label="Walkthrough steps">
        {SLIDES.map((slide, idx) => {
          const done = isCompleted || idx < currentIndex;
          const active = !isCompleted && idx === currentIndex;
          return (
            <button
              key={slide.step}
              type="button"
              className={`cw-stepper-pill${active ? " is-active" : ""}${done ? " is-done" : ""}`}
              aria-current={active ? "step" : undefined}
              onClick={() => {
                setIsCompleted(false);
                setCurrentIndex(idx);
              }}
            >
              <span className="cw-stepper-num">{done ? "✓" : slide.step}</span>
              <span className="cw-stepper-text">{slide.category}</span>
            </button>
          );
        })}
      </nav>

      {/* Main Slideshow or Completion Screen */}
      {isCompleted ? (
        <article className="cw-card cw-walkthrough-complete" aria-live="polite">
          <div className="cw-complete-badge" aria-hidden="true">
            ✓
          </div>
          <h2>You&apos;re Ready to Use ClauseWise!</h2>
          <p className="lede">
            You&apos;ve completed the guided tour of the end-to-end tender compliance workflow.
          </p>

          <div className="cw-complete-grid">
            {SLIDES.map((slide, idx) => (
              <button
                key={slide.step}
                type="button"
                className="cw-complete-stage-btn"
                onClick={() => {
                  setIsCompleted(false);
                  setCurrentIndex(idx);
                }}
              >
                <span className="cw-complete-stage-check">✓</span>
                <div>
                  <strong>
                    Step {slide.step}: {slide.title}
                  </strong>
                  <span>{slide.category}</span>
                </div>
              </button>
            ))}
          </div>

          <div className="cw-complete-actions">
            <button
              type="button"
              className="button"
              onClick={() => onNavigate("dashboard")}
            >
              Go to Dashboard
            </button>
            <button
              type="button"
              className="button button-secondary"
              onClick={handleRestart}
            >
              Restart Walkthrough
            </button>
          </div>
        </article>
      ) : (
        <article
          key={activeSlide.step}
          className="cw-card cw-slide-card"
          aria-live="polite"
        >
          <div className="cw-slide-content">
            <div className="cw-slide-meta">
              <span className="cw-slide-badge">
                Step {String(activeSlide.step).padStart(2, "0")} · {activeSlide.category}
              </span>
              <span className="material-symbols-outlined cw-slide-icon" aria-hidden="true">
                {activeSlide.icon}
              </span>
            </div>

            <h2>{activeSlide.title}</h2>
            <p className="cw-slide-purpose">{activeSlide.purpose}</p>

            <div className="cw-slide-block">
              <h3>What you need to do</h3>
              <ul className="cw-slide-checklist">
                {activeSlide.whatToDo.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </div>

            <div className="cw-slide-outcome">
              <strong>Expected outcome</strong>
              <p>{activeSlide.expectedOutcome}</p>
            </div>

            <div className="cw-slide-tip" role="note">
              <strong>Tip:</strong> {activeSlide.tip}
            </div>

            <div className="cw-slide-cta-row">
              <button
                type="button"
                className="button"
                onClick={() => onNavigate(activeSlide.destination)}
              >
                {activeSlide.ctaLabel}
              </button>
            </div>
          </div>

          <div className="cw-slide-visual">
            <SlidePreview step={activeSlide.step} companyName={companyName} />
          </div>
        </article>
      )}

      {/* Bottom Slideshow Navigation */}
      <footer className="cw-card cw-walkthrough-footer">
        <button
          type="button"
          className="button button-secondary"
          disabled={!isCompleted && currentIndex === 0}
          onClick={handlePrev}
        >
          ← Previous
        </button>

        <div className="cw-footer-center">
          <div className="cw-footer-dots" aria-hidden="true">
            {SLIDES.map((slide, idx) => (
              <span
                key={slide.step}
                className={`cw-footer-dot${
                  !isCompleted && idx === currentIndex ? " is-active" : ""
                }${isCompleted || idx < currentIndex ? " is-done" : ""}`}
              />
            ))}
          </div>
          <span className="cw-footer-counter">
            {isCompleted
              ? `Completed ${SLIDES.length} of ${SLIDES.length}`
              : `Step ${currentIndex + 1} of ${SLIDES.length}`}
          </span>
        </div>

        {!isCompleted ? (
          <button type="button" className="button" onClick={handleNext}>
            {currentIndex === SLIDES.length - 1 ? "Finish →" : "Next →"}
          </button>
        ) : (
          <button
            type="button"
            className="button"
            onClick={() => onNavigate("dashboard")}
          >
            Go to Dashboard
          </button>
        )}
      </footer>

      {/* Compact Reference Sections */}
      <div className="cw-flow-rules-grid">
        <article className="cw-card cw-flow-rule-card">
          <h3>PDF Upload Rules &amp; Guidelines</h3>
          <ul>
            <li>
              <strong>Searchable PDFs only:</strong> Scanned image-only PDFs require OCR and are
              flagged as <code>Needs OCR</code>.
            </li>
            <li>
              <strong>Maximum file size:</strong> <strong>25 MB</strong> per file.
            </li>
            <li>
              <strong>Maximum pages:</strong> <strong>500 pages</strong> per file.
            </li>
            <li>
              <strong>Batch processing:</strong> Large PDFs are processed in{" "}
              <strong>15-page AI batches</strong>.
            </li>
            <li>
              <strong>Live controls:</strong> Upload cards show live progress and a{" "}
              <strong>Cancel</strong> option.
            </li>
          </ul>
        </article>

        <article className="cw-card cw-flow-rule-card cw-golden-rules-card">
          <h3>Golden Rules for Accurate Results</h3>
          <ol className="cw-golden-rules-list">
            <li>
              <strong>One Company per Evidence Vault:</strong> Never mix documents from different
              companies in the same workspace.
            </li>
            <li>
              <strong>Approve Before Advancing:</strong> Review and approve extracted evidence and
              original tender clauses before running corrigendum or compliance analysis.
            </li>
            <li>
              <strong>Zero Hallucination Guard:</strong> Every AI-generated candidate must be
              matched to an exact PDF page excerpt. Human review confirms final eligibility.
            </li>
          </ol>
        </article>
      </div>
    </section>
  );
}
