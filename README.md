# ClauseWise

ClauseWise is an authenticated workspace for company evidence
management, tender analysis, corrigendum version tracking, and explainable
compliance assessment. It provides
company-scoped records, separate private storage for company and tender
documents, source-cited PDF extraction, and human-reviewed evidence and
requirement history.

Email OTP sign-in, hashed sessions, company memberships, and admin/reviewer/viewer
roles are enforced by the API. Company workspace access is checked on every scoped
request. Viewer members can read; reviewers and admins can upload and review;
company profile and member management require an admin. Compliance assessment uses
only approved tender requirements and approved company evidence.

Before production deployment, set `ENVIRONMENT=production`, provide a unique
`AUTH_SECRET_KEY` of at least 32 characters, configure SMTP, set
`AUTH_EXPOSE_DEV_OTP=false`, and use HTTPS CORS origins. Production startup rejects
the local OTP shortcut and weak/default secrets. Legacy company rows without a
membership are intentionally inaccessible until an administrator associates them
through a controlled migration; signing in never grants ownership automatically.
The current deployment still requires an operator to provide SMTP and identity
provider credentials; Google Workspace and passkey sign-in are not connected.

## Requirements

- Python 3.12
- Node.js 22.12 or newer in the 22.x line
- npm

## Configure

Copy `backend/.env.example` to `backend/.env` and
`frontend/.env.example` to `frontend/.env.local` if you need to change defaults.
The defaults work for local development; no secrets are required.

## Run the backend

```sh
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m alembic upgrade head
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8765
```

The API and interactive API documentation are available at
`http://127.0.0.1:8765/api/v1` and `http://127.0.0.1:8765/docs`. Check
`http://127.0.0.1:8765/api/v1/health` for the API health response.

## Run the frontend

In another terminal:

```sh
cd frontend
npm ci
npm run dev
```

Open the Vite URL shown in the terminal (normally `http://localhost:5173`).
The workspace can create and select company profiles through the API.
Select a company to create tenders and upload one original PDF per tender. The
backend accepts PDF files up to 25 MiB and stores them outside the public
frontend. The maximum upload size and PDF page count (default 500) can be
changed with `TENDER_UPLOAD_MAX_BYTES` and `TENDER_PDF_MAX_PAGES`.

Original tender analysis defaults to deterministic text-pattern rules when no
LLM provider is enabled. Company evidence always uses the configured local
Ollama provider, independent of the tender-analysis selection. Corrigendum
analysis also requires local Ollama. Both fail explicitly if it is unavailable;
neither falls back to rule-based or unverified results. The backend defines a provider-independent
structured LLM interface. An LLM provider receives the PyMuPDF page text and
must return Pydantic-validated requirements with category, exact source wording,
and a one-based page number. A deterministic source validator rejects
passages not present on their cited pages. Original requirements remain
unverified candidates until a person reviews them; no missing requirement is
inferred. Pages with little selectable text are OCR-processed locally with
RapidOCR and CPU ONNX Runtime before AI analysis. Pages that already contain
text skip OCR. The first OCR page may take longer while its models warm up.

Corrigendum processing uses the configured local Ollama provider. It does not
fall back to rule-based analysis: if Ollama is unavailable or its output fails
validation, processing fails explicitly and can be retried after correcting the
problem. Every detected change remains pending until it is approved or
rejected. Only approved changes affect the latest requirement set; the
original requirements and every amendment decision are retained as history.
Corrigenda have an upload sequence, and earlier documents must be successfully
processed and all their detected changes resolved before a later corrigendum
can be analyzed or approved.

### Optional local Ollama provider

The default remains `TENDER_LLM_PROVIDER=rule_based`. To enable local Ollama,
start Ollama and ensure the model is available:

```sh
ollama serve
ollama pull qwen2.5:3b
```

Set these values in `backend/.env`:

```dotenv
TENDER_LLM_PROVIDER=ollama
OLLAMA_URL=http://127.0.0.1:11434/api/chat
OLLAMA_MODEL=qwen2.5:3b
OLLAMA_TIMEOUT_SECONDS=120
```

Company evidence extraction uses these same Ollama settings regardless of
`TENDER_LLM_PROVIDER`, which only selects original tender analysis behavior. If
Ollama is unavailable or returns unsupported output, company evidence processing
fails explicitly and can be retried; it is not analyzed by the tender
rule-based extractor.

The provider sends the Pydantic response model's JSON Schema to Ollama's
structured-output `format` field and validates the returned content through the
existing Pydantic and source-page checks. The configured URL is restricted to a
loopback host; no paid or cloud provider is used. Connection, timeout, malformed
JSON, and unexpected response errors fail processing rather than silently
falling back to rule-based results. Tests mock Ollama responses and need no
running server or API key.

Other providers can be added by implementing
`StructuredLLMProvider.generate_structured` and returning the supplied schema
or its JSON representation.
Unexpected processing failures are recorded on the job/document and can be
retried from the workspace. Jobs are persisted in SQLite and dispatched with
FastAPI background tasks; there is not yet a separate worker process, so a
server interruption during processing may leave a job requiring operational
recovery.

## Test and build

```sh
cd backend
./.venv/bin/python -m pytest
./.venv/bin/python -m alembic upgrade head
./.venv/bin/python -m pip check
```

```sh
cd frontend
npm test
npm run build
```

The backend uses SQLite by default and stores `clausewise.db` relative to the
backend working directory. Tender PDFs are stored in
`backend/var/tender_documents`; company PDFs are stored separately in
`backend/var/company_documents`. Both locations are private backend storage,
not frontend assets. Database schema changes must be made through Alembic
migrations.

The tender API is under `/api/v1/companies/{company_id}/tenders` and includes
tender create/list/retrieve/update, original PDF upload and processing status,
retry, and extracted requirement retrieval. The OpenAPI docs at `/docs` show
the full request and response schemas.

Extracted requirements remain pending candidates until reviewed in the
workspace. Reviewers can edit the proposed wording without changing the
extracted original wording or its source document/page, then approve or reject
each candidate. The `review_status` and review timestamp are persisted.
`GET /api/v1/companies/{company_id}/tenders/{tender_id}/requirements` returns
all current candidates, while
`GET /api/v1/companies/{company_id}/tenders/{tender_id}/verified-requirements`
returns only approved requirements; rejected and pending candidates are
excluded. Editing and review actions are limited to pending requirements.
If a completed original-PDF analysis returned no candidates, the workspace
shows any possible-miss warning from a rule-based check; that check never
creates requirement candidates. Review the full source PDF and explicitly
confirm when it contains no requirements. **Reanalyze original PDF** remains
available while no requirement candidates exist, and extracted candidates
still require human approval.

### Company evidence workflow

1. Select a company and upload one or more company PDF files in **Company
   evidence**. Each file is stored separately from tender documents and gets a
   durable evidence-extraction job.
2. With `TENDER_LLM_PROVIDER=ollama`, local Qwen receives the extracted page
   text and returns structured evidence candidates. Every candidate retains
   exact source wording, a source page, and its company document. Values and
   stated periods must be exact excerpts from the cited wording; uncertain
   interpretations are marked separately.
3. Use **View original PDF alongside evidence** to inspect the source. Edit,
   approve, or reject each candidate. Edits do not change the stored source
   wording or page. No candidate is approved automatically.
4. Only approved records are returned by
   `GET /api/v1/companies/{company_id}/verified-evidence`; pending and rejected
   records are excluded. Review status and timestamps persist across reloads.
5. Failed extraction can be retried from the document card. Scanned pages are
   OCR-processed locally before evidence extraction; unclear scans may still
   need a higher-quality copy and human review.

Company evidence endpoints are under `/api/v1/companies/{company_id}`:

- `POST /documents` uploads one PDF; the workspace can submit multiple files.
- `GET /documents` lists company documents and processing state.
- `GET /documents/{document_id}/file` serves that company's private source PDF.
- `POST /documents/{document_id}/retry` retries a failed evidence job.
- `GET /evidence` lists candidates, optionally filtered by `review_status`.
- `PATCH /evidence/{evidence_id}` edits a pending candidate.
- `POST /evidence/{evidence_id}/review` approves or rejects a pending candidate.
- `GET /verified-evidence` returns only approved evidence.

### Corrigendum workflow

1. Create a tender and upload its original searchable PDF.
2. Review and approve at least one original requirement to establish the
   baseline. If the original analysis completed with no candidates, use
   **Reanalyze original PDF** and review the new candidates.
3. Configure and run local Ollama as described above, then upload a corrigendum
   PDF from the tender workspace. The UI accepts one PDF per upload; multiple
   corrigenda are supported and assigned a chronological sequence.
4. Compare each detected addition, modification, or removal with its baseline.
   The interface shows the prior and amended wording, source documents, page
   numbers, and review status. Edit wording if needed, then approve or reject
   each change. Pending and rejected changes never alter the current set.
5. Use **Latest approved requirements** for the effective set and
   **Requirement version history** for the complete amendment record. Resolve
   a corrigendum before processing the next one.

Corrigendum endpoints use
`/api/v1/companies/{company_id}/tenders/{tender_id}`:

- `POST /corrigenda` uploads a corrigendum PDF; `GET /corrigenda` lists uploads.
- `POST /corrigenda/{document_id}/retry` retries a failed processing job.
- `GET /corrigenda/{document_id}/changes` lists its detected changes.
- `PATCH /corrigenda/{document_id}/changes/{change_id}` edits pending wording.
- `POST /corrigenda/{document_id}/changes/{change_id}/review` approves or rejects
  a pending change.
- `GET /latest-requirements` returns only the latest approved version of each
  requirement; `GET /requirement-history` returns the retained change history.
An upload is rejected with `no_approved_baseline` until at least one original
requirement has been approved. A failed earlier corrigendum can be retried
after the baseline is established.

Alembic migrations add ordered corrigendum history and isolated company
document, evidence-run, and human-review tables. Apply them with
`python -m alembic upgrade head` from `backend/`. Corrigendum downgrade is
intentionally refused if any tender has multiple corrigenda, because the older
schema cannot represent them without losing data.

### Manual Phase 5 check

After starting the backend and frontend with local Ollama enabled, select a
company and upload searchable PDFs containing business information, turnover
with a financial year, prior experience, technical capabilities, and
certification validity. Confirm each document's processing status and review
the exact wording in the source PDF viewer. Edit one candidate, approve it,
reject another, and refresh the page to confirm decisions persist. Confirm only
approved items are returned by `/verified-evidence`. Upload a non-PDF to verify
file validation, and simulate an unavailable Ollama service to verify explicit
failure and retry; no evidence is approved or generated by rule-based fallback.

### Manual Phase 4 check

After starting the backend and frontend and enabling Ollama, create a company
and tender, upload an original PDF with an explicit turnover requirement, and
approve the extracted requirement. Upload a corrigendum changing that number.
Confirm the candidate is pending and the latest approved set still contains
the original wording. Edit and approve it, then confirm the latest set reflects
the edit while history preserves both source references. Upload a second
corrigendum and verify its original side references the approved first
amendment. Reject a detected change and confirm it does not affect the latest
set. Scanned pages are OCR-processed locally; an unreadable PDF or unavailable
Ollama should show an explicit processing state/error. No rule-based corrigendum
fallback is provided.

### Compliance assessment workflow

The tender workspace can run a new assessment after the original tender PDF has
been processed. Each run selects the latest approved requirement version,
including only human-approved corrigendum changes, and approved company
evidence. Pending and rejected evidence are excluded. Results are immutable
history entries with requirement and evidence source wording, document names,
and page numbers; reassessment creates another entry rather than replacing an
earlier result.

The assessment agent uses deterministic INR threshold and experience-duration
comparisons where the requirement wording and evidence are unambiguous. Missing
approved evidence is **Insufficient Evidence**. Unsupported source passages,
conflicting values, uncertain evidence, and categories without a deterministic
comparison are **Requires Review**. The agent does not use an LLM to decide
eligibility or infer evidence. A corrigendum wording that contains statements
not present in its cited source passage is marked unsupported and cannot produce
a definitive assessment.

Assessment endpoints are nested under
`/api/v1/companies/{company_id}/tenders/{tender_id}/assessments`:

- `POST /assessments` creates a new assessment.
- `GET /assessments` lists prior assessment summaries.
- `GET /assessments/{assessment_id}` returns the saved result and evidence
  snapshots.

To manually verify the Phase 6 demonstration, approve a tender requirement
amended to INR 1 crore and approve company turnover evidence of INR 75 lakh.
Run an assessment from the tender workspace; it should be **Non-Compliant**,
cite the amended tender page and company evidence page, and retain the result in
assessment history after a later reassessment. Pending or rejected evidence
must not affect the comparison.

### LangGraph tender-to-compliance workflow

The tender workspace's **Compliance assessment** panel can start a resumable
workflow that validates the company and tender, processes the original tender
when necessary, processes existing corrigenda in sequence, extracts selected
company documents, validates approved source references, and invokes the
existing deterministic compliance assessment. It pauses at every requirement,
corrigendum, and evidence review checkpoint. Corrigenda with no extracted
changes require explicit confirmation before the workflow continues. Pending,
rejected, or source-unsupported records cannot be used for assessment.

Workflow runs, stage events, retries, and assessment associations are persisted
in SQLite. LangGraph checkpoints are stored separately at
`WORKFLOW_CHECKPOINT_DB_PATH` (default
`backend/var/workflow_checkpoints.sqlite`). A workflow created with the same
inputs is deduplicated while active; workflow-created assessments are
idempotent, while direct assessment requests continue to create new history
entries. Failed workflows can be retried from the workspace. Review actions
and document-job completion resume matching workflows automatically.

Active executions renew their 30-minute database lease while running. A
background recovery scan checks every 10 seconds for queued workflows and
running workflows whose lease has expired, then resumes them from their
LangGraph checkpoint. Workflow database commits are fenced by the current
lease token so a stale worker cannot persist changes after another runner
takes over. Workflows waiting for human review or a document job remain paused
until the corresponding review or job-completion action requests a resume.

Workflow endpoints are nested under
`/api/v1/companies/{company_id}/tenders/{tender_id}/workflows`:

- `POST /workflows` starts a run with an idempotency key and selected company
  document IDs.
- `GET /workflows` lists the tender's workflow history.
- `GET /workflows/{workflow_id}` returns status, current stage, review/job
  checkpoint, errors, completed stages, and audit events.
- `POST /workflows/{workflow_id}/resume` resumes a paused workflow.
- `POST /workflows/{workflow_id}/retry` retries a failed stage.

For a manual end-to-end check, start both servers and enable the local Ollama
provider for corrigendum and company evidence extraction. Upload and review an
original tender requirement, then upload one or more corrigenda and company
PDFs. In **Compliance assessment**, select the company documents and start the
workflow. Review original requirements in the tender workspace, approve or
reject each corrigendum change (or explicitly confirm no changes), then review
the selected company evidence. Verify that progress advances only after each
human decision and that the final result cites approved source pages. To check
failure recovery, stop Ollama during a corrigendum/evidence extraction, confirm
the workflow reports failure without creating an assessment, restore Ollama,
and choose **Retry workflow**. Login and role-based access remain deferred;
this development workspace must not be exposed to untrusted users.
