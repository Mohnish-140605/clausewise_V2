<a id="top"></a>
<p align="center">
  <img src="docs/assets/clausewise-logo.svg" alt="ClauseWise" width="360" />
</p>

<h1 align="center">Tender intelligence with evidence you can verify.</h1>

<p align="center">
  ClauseWise turns tender documents, amendments, and company records into a reviewed,
  source-linked compliance workspace. People approve the evidence and requirements;
  deterministic assessment rules explain the comparisons they can support.
</p>

<p align="center">
  <a href="https://www.python.org/">
    <img alt="Python 3.12+" src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white" />
  </a>
  <a href="https://fastapi.tiangolo.com/">
    <img alt="FastAPI 0.165" src="https://img.shields.io/badge/FastAPI-0.165-009688?logo=fastapi&logoColor=white" />
  </a>
  <a href="https://react.dev/">
    <img alt="React 19" src="https://img.shields.io/badge/React-19-149ECA?logo=react&logoColor=white" />
  </a>
  <a href="https://www.typescriptlang.org/">
    <img alt="TypeScript 7" src="https://img.shields.io/badge/TypeScript-7-3178C6?logo=typescript&logoColor=white" />
  </a>
  <a href="https://www.sqlite.org/">
    <img alt="SQLite" src="https://img.shields.io/badge/SQLite-current%20storage-003B57?logo=sqlite&logoColor=white" />
  </a>
  <a href="https://www.docker.com/">
    <img alt="Docker Compose deployment" src="https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white" />
  </a>
  <img alt="Development status" src="https://img.shields.io/badge/status-active%20development-64748B" />
</p>

<p align="center">
  <a href="#overview">Overview</a> ·
  <a href="#features">Features</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#getting-started">Get started</a> ·
  <a href="#api-overview">API</a> ·
  <a href="#deployment">Deployment</a>
</p>

---

## Table of contents

- [Overview](#overview)
- [Features](#features)
- [Technology stack](#technology-stack)
- [Architecture](#architecture)
- [Document workflows](#document-workflows)
- [Repository layout](#repository-layout)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [API overview](#api-overview)
- [Security and review model](#security-and-review-model)
- [Testing and quality checks](#testing-and-quality-checks)
- [Deployment](#deployment)
- [Known limitations and production requirements](#known-limitations-and-production-requirements)
- [Roadmap opportunities](#roadmap-opportunities)
- [Contributing](#contributing)
- [License](#license)

## Overview

Tender teams often have to reconcile long procurement documents, later
corrigenda, and evidence spread across company records. ClauseWise keeps those
sources and decisions together. Extracted statements retain document and page
references, remain reviewable, and do not become approved records automatically.

The system supports a company-scoped workspace for tender requirements, company
evidence, amendment history, and compliance assessments. Its assessment engine
uses deterministic comparisons for supported INR thresholds and experience
durations. Missing evidence is reported as **Insufficient Evidence**; ambiguous,
conflicting, unsupported, or out-of-scope comparisons are marked **Requires
Review**.

Assessment outcomes also include **Compliant**, **Partially Compliant**, and
**Non-Compliant** when the configured comparison is supported by approved
source material.

> [!IMPORTANT]
> ClauseWise is in active development. The included Docker Compose deployment is
> suitable for staging or a small, single-host pilot. See
> [deployment limitations](#known-limitations-and-production-requirements)
> before using it with production data or availability requirements.

## Features

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>Tender intelligence</h3>
      <p>Upload an original tender PDF, extract candidate requirements, retain exact source wording and page references, then review each candidate before it becomes an approved baseline.</p>
    </td>
    <td width="50%" valign="top">
      <h3>Corrigendum history</h3>
      <p>Process amendments in upload order against the latest approved requirement version. Review proposed additions, changes, and removals while retaining prior wording and decision history.</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>Company evidence</h3>
      <p>Keep company PDFs in company-scoped private storage. Review, edit, approve, or reject extracted evidence with the source document and page attached.</p>
    </td>
    <td width="50%" valign="top">
      <h3>Explainable assessment</h3>
      <p>Compare approved tender requirements with approved evidence. Preserve assessment results and citations; route uncertain or unsupported comparisons for human review.</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>Resumable workflow</h3>
      <p>Coordinate tender processing, amendment review, evidence extraction, and assessment through a LangGraph workflow with persisted checkpoints, review pauses, retries, and recovery scans.</p>
    </td>
    <td width="50%" valign="top">
      <h3>Source-grounded extraction</h3>
      <p>Validate structured model output against the cited PDF page. Scanned pages can be OCR-processed locally; model output remains a candidate until a person reviews it.</p>
    </td>
  </tr>
</table>

## Technology stack

| Area | Implemented technology | Notes |
| --- | --- | --- |
| Web client | React 19, TypeScript 7, Vite 8 | Single-page application; Vitest and Testing Library are used for frontend tests. |
| API | Python 3.12+, FastAPI, Uvicorn | Pydantic schemas and settings; SQLAlchemy for database access. |
| Database and migrations | SQLite, SQLAlchemy, Alembic | SQLite is the configured default and the database used by the included Compose deployment. |
| Tender PDF processing | PyMuPDF | Extracts page text and preserves one-based source-page references. |
| OCR | RapidOCR, ONNX Runtime, CPU | Used locally for pages with little selectable text. |
| Structured extraction | In-repository rule-based interpreter; optional local Ollama | Ollama is required for company evidence and corrigendum extraction. Original-tender extraction can use rules or Ollama. |
| Workflow orchestration | LangGraph, SQLite checkpointer | Persists workflow checkpoints separately from application records. |
| Authentication | Email OTP, optional Google OAuth, bearer sessions | SMTP and OAuth credentials are supplied by the operator. |
| Container deployment | Docker, Nginx, Caddy, Compose | Caddy terminates HTTPS; Nginx serves the built frontend and proxies API requests. |
| Quality checks | pytest, Vitest, React Testing Library, TypeScript compiler | Tests are located in `backend/tests` and alongside frontend features. |

The default tender interpreter is deterministic rule-based extraction unless
`TENDER_LLM_PROVIDER=ollama` is configured. Company evidence and corrigendum
extraction always use the configured local Ollama provider; there is no
rule-based fallback for those operations.

## Architecture

### System overview

```mermaid
flowchart LR
  User[Workspace user] --> Browser[React and TypeScript client]
  Browser -->|HTTPS in Compose deployment| Edge[Caddy TLS proxy]
  Edge --> Web[Nginx static frontend and API proxy]
  Browser -->|Local development| API[FastAPI API]
  Web --> API

  subgraph Backend[FastAPI application]
    API --> Auth[OTP and Google OAuth]
    API --> Scope[Company membership and role checks]
    API --> Tender[Tender services]
    API --> Amend[Corrigendum services]
    API --> Evidence[Company evidence services]
    API --> Assess[Deterministic assessment service]
    API --> Workflow[LangGraph workflow runner]
    Tender --> Extract[PDF page extraction and conditional OCR]
    Amend --> Extract
    Evidence --> Extract
    Extract --> Rules[Rule-based original-tender interpreter]
    Extract --> Ollama[Local Ollama structured provider]
    Rules --> Validate[Schema and source-page validation]
    Ollama --> Validate
    Validate --> Candidates[Pending candidates]
    Candidates --> Review[Human review]
    Review --> Approved[Approved requirements and evidence]
    Approved --> Assess
    Extract -. scanned pages .-> OCR[RapidOCR and ONNX Runtime]
    OCR -. recognized text .-> Extract
    Workflow --> Tender
    Workflow --> Amend
    Workflow --> Evidence
    Workflow --> Assess
  end

  Auth --> SMTP[Configured SMTP relay]
  Auth -. optional .-> Google[Google OAuth]
  Scope --> DB[(SQLite application database)]
  Tender --> Files[(Private tender document storage)]
  Evidence --> CompanyFiles[(Private company document storage)]
  Assess --> DB
  Workflow --> DB
  Workflow --> Checkpoints[(SQLite LangGraph checkpoints)]
```

### Trust and persistence boundaries

- The browser calls the API using bearer sessions. Company routes verify the
  authenticated user's membership before returning company-scoped data.
- Original PDFs and company PDFs are written to separate backend storage
  locations. File download routes enforce the same company membership boundary.
- Application data and workflow checkpoints are stored in separate SQLite
  databases by default. The Compose configuration puts them and document storage
  on a persistent Docker volume.
- LLMs produce structured candidates. A source validator checks cited wording
  against extracted page text; a human still makes the approval decision.
- Workflow records and LangGraph checkpoints support paused review and workflow
  recovery. Document jobs are persisted and dispatched as FastAPI background
  tasks; they are not handled by a separate worker service.

## Document workflows

### Original tender to approved requirements

```mermaid
flowchart LR
  Upload[Upload original PDF] --> Store[Private tender storage]
  Store --> Text[Extract per-page text with PyMuPDF]
  Text --> Check{Selectable text sufficient?}
  Check -->|No| OCR[Local OCR with RapidOCR and ONNX]
  Check -->|Yes| Provider{Configured tender interpreter}
  OCR --> Provider
  Provider -->|Default| Rules[Rule-based candidate extraction]
  Provider -->|Optional| LLM[Structured Ollama output]
  Rules --> Validate[Validate source wording and page]
  LLM --> Validate
  Validate --> Pending[Pending requirement candidates]
  Pending --> Review{Human review}
  Review -->|Approve| Approved[Approved requirement baseline]
  Review -->|Edit| Edit[Edit candidate wording]
  Edit --> Review
  Review -->|Reject| Rejected[Persist rejection]
```

A completed analysis with no candidates does not imply that the tender has no
requirements. The workspace can request an explicit confirmation after a person
reviews the source PDF.

### Company PDF to verified evidence

```mermaid
flowchart LR
  Upload[Upload company PDF] --> Store[Company-scoped private storage]
  Store --> Text[Extract page text]
  Text --> Check{OCR needed?}
  Check -->|Yes| OCR[Local RapidOCR and ONNX]
  Check -->|No| Ollama[Local Ollama structured extraction]
  OCR --> Ollama
  Ollama --> Validate[Validate candidate and source reference]
  Validate --> Pending[Pending evidence candidates]
  Pending --> Review{Human review}
  Review -->|Approve| Verified[Approved company evidence]
  Review -->|Edit| Edit[Edit candidate]
  Edit --> Review
  Review -->|Reject| Rejected[Persist rejection]
  Verified --> Assessment[Eligible as assessment evidence]
```

Company evidence extraction requires Ollama even when original tender analysis
is configured to use rule-based extraction.

### Corrigendum to a new requirement version

```mermaid
flowchart LR
  Baseline[Latest approved requirement version] --> Compare
  Upload[Upload corrigendum PDF] --> Sequence[Assign upload sequence]
  Sequence --> Text[Extract source page text]
  Text --> Ollama[Local Ollama structured comparison]
  Ollama --> Validate[Check change against cited source]
  Compare[Compare with approved baseline] --> Ollama
  Validate --> Pending[Pending additions, modifications, or removals]
  Pending --> Review{Human review}
  Review -->|Approve| NewVersion[Append approved change to current version]
  Review -->|Edit| Edit[Edit candidate wording]
  Edit --> Review
  Review -->|Reject| History[Retain rejection and prior wording]
  NewVersion --> History
  History --> Baseline
```

Corrigenda are processed in sequence. Earlier amendments must be processed and
resolved before a later amendment can be analyzed or approved. Changes never
become effective while pending or rejected.

### End-to-end compliance workflow

```mermaid
flowchart TD
  Start[Start workflow with selected company documents] --> Validate[Validate company and tender]
  Validate --> Original{Original tender processed?}
  Original -->|No| ProcessOriginal[Process original tender]
  ProcessOriginal --> ReviewOriginal[Pause for requirement review]
  Original -->|Yes| Corrigenda
  ReviewOriginal --> Corrigenda[Process unresolved corrigenda in sequence]
  Corrigenda --> ReviewChanges[Pause for change review or no-change confirmation]
  ReviewChanges --> Evidence[Extract selected company evidence]
  Evidence --> ReviewEvidence[Pause for evidence review]
  ReviewEvidence --> Assess[Run deterministic compliance assessment]
  Assess --> Done[Persist assessment and workflow events]
  Start -. checkpoints and lease recovery .-> Recovery[(Workflow DB and LangGraph SQLite checkpoints)]
  Validate -.-> Recovery
  ReviewOriginal -. resume after decision .-> Recovery
  ReviewChanges -. resume after decision .-> Recovery
  ReviewEvidence -. resume after decision .-> Recovery
  Assess -.-> Recovery
```

Review pauses are intentional. Workflow-created assessments are idempotent for
matching workflow inputs; direct assessment requests create a new history item.

## Repository layout

```text
.
├── backend/
│   ├── app/
│   │   ├── agents/          # Tender, evidence, corrigendum, and assessment logic
│   │   ├── api/v1/routes/   # FastAPI route handlers
│   │   ├── documents/       # PDF extraction and upload validation
│   │   ├── models/          # SQLAlchemy persistence models
│   │   ├── repositories/    # Database query boundaries
│   │   ├── schemas/         # Pydantic API schemas
│   │   ├── services/        # Authentication and application services
│   │   ├── storage/         # Private PDF storage adapters
│   │   └── workflows/       # LangGraph graph and workflow state
│   ├── migrations/          # Alembic environment and version scripts
│   ├── tests/               # API, agent, workflow, and migration tests
│   ├── Dockerfile
│   └── requirements*.txt
├── deploy/
│   └── Caddyfile            # HTTPS edge proxy configuration
├── docs/assets/
│   └── clausewise-logo.svg  # README wordmark
├── frontend/
│   ├── src/api/             # Typed API clients
│   ├── src/components/      # Shared interface components
│   ├── src/features/        # Authentication, workspace, tender, evidence UI
│   ├── deploy/nginx.conf    # Static SPA server and API reverse proxy
│   ├── Dockerfile
│   └── package.json
├── compose.yaml
├── deploy.env.example
└── README.md
```

## Getting started

### Prerequisites

- Python 3.12
- Node.js 22.12 or newer in the 22.x line
- npm
- Ollama only for company evidence, corrigendum processing, or Ollama-based
  original-tender extraction

### 1. Configure the backend

```powershell
cd backend
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
python -m alembic upgrade head
```

On macOS or Linux, use the platform-specific virtual environment commands:

```sh
cd backend
cp .env.example .env
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m alembic upgrade head
```

The example backend environment selects Ollama for original tender analysis.
For rule-based original tender analysis, set `TENDER_LLM_PROVIDER=rule_based`.
Company evidence and corrigendum extraction still require a loopback Ollama
service. Start Ollama in one terminal:

```powershell
ollama serve
```

In another terminal, download the configured model:

```powershell
ollama pull qwen2.5:3b
```

### 2. Configure and run the frontend

In a separate terminal:

```powershell
cd frontend
Copy-Item .env.example .env.local
npm ci
npm run dev
```

Open <http://localhost:5173>. The frontend API base URL defaults to
`http://127.0.0.1:8765/api/v1`; change `VITE_API_BASE_URL` in
`frontend/.env.local` when using another backend URL.

### 3. Start the API

In the backend terminal, after the migration command above:

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8765
```

Health check: <http://127.0.0.1:8765/api/v1/health>.
Interactive API reference: <http://127.0.0.1:8765/docs>.

The local example enables development OTP responses and is not suitable for
public exposure. For production restrictions, see
[Security](#security-and-review-model) and
[Deployment](#deployment).

## Configuration

Settings are provided through environment variables. For local development,
Pydantic Settings also reads `backend/.env`. The container deployment reads
`deploy.env` and stores persistent runtime state under `/data`.

| Variable | Purpose | Production guidance |
| --- | --- | --- |
| `ENVIRONMENT` | Enables production auth validation. | Set to `production`. |
| `AUTH_SECRET_KEY` | HMAC key for OTP/session-related token hashing and OAuth state. | Set a unique secret of at least 32 characters; never reuse the development default. |
| `AUTH_EXPOSE_DEV_OTP` | Includes OTP in the local development response. | Must be `false`. |
| `SMTP_HOST`, `SMTP_FROM_EMAIL` | Delivers email sign-in codes. | Required in production. Add SMTP username/password if the relay requires auth. |
| `FRONTEND_APP_URL` | OAuth callback return destination. | Use the public HTTPS app origin. |
| `CORS_ORIGINS` | Browser API origins allowed by FastAPI. | Use HTTPS origins only. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Enables Google OAuth when both values are set. | Store as secrets and rotate if exposed. |
| `GOOGLE_REDIRECT_URI` | Google OAuth callback URL. | Must use HTTPS in production when Google OAuth is configured. |
| `DATABASE_URL` | SQLAlchemy application database. | SQLite is the supported default and Compose database; Compose mounts it persistently. |
| `TENDER_LLM_PROVIDER` | Original tender extraction: `rule_based` or `ollama`. | Ollama must be reachable on a loopback HTTP endpoint when selected. |
| `OLLAMA_URL`, `OLLAMA_MODEL`, `OLLAMA_TIMEOUT_SECONDS` | Local Ollama endpoint and inference configuration. | Required for evidence and corrigendum extraction regardless of tender provider. |
| `TENDER_DOCUMENT_STORAGE_DIR`, `COMPANY_DOCUMENT_STORAGE_DIR` | Separate private document stores. | Point to persistent storage and protect access/backups. |
| `WORKFLOW_CHECKPOINT_DB_PATH` | LangGraph checkpoint database. | Persist it with the application workflow records. |
| `TENDER_UPLOAD_MAX_BYTES`, `TENDER_PDF_MAX_PAGES` | PDF upload and page-count limits. | Defaults are 25 MiB and 500 pages. |

See [backend/.env.example](backend/.env.example),
[frontend/.env.example](frontend/.env.example), and
[deploy.env.example](deploy.env.example) for the checked-in templates. Never put
real secrets in these example files.

## API overview

All endpoints are prefixed with `/api/v1`. The interactive reference is
available at `/docs` when the API is running. Company-scoped endpoints require
a bearer session and membership in the target company.

| Area | Representative endpoints |
| --- | --- |
| Authentication | `POST /api/v1/auth/request-otp`, `POST /api/v1/auth/verify-otp`, `GET /api/v1/auth/me`, `POST /api/v1/auth/logout`; Google: `GET /api/v1/auth/google/config`, `GET /api/v1/auth/google/login`, `GET /api/v1/auth/google/callback`, `POST /api/v1/auth/google/token`. |
| Companies and members | `GET/POST /api/v1/companies`, `GET/PATCH /api/v1/companies/{company_id}`, `GET/POST /api/v1/companies/{company_id}/members`. |
| Tender management | `GET, POST /api/v1/companies/{company_id}/tenders`<br>`GET, PATCH /api/v1/companies/{company_id}/tenders/{tender_id}` |
| Tender documents | `GET, POST /api/v1/companies/{company_id}/tenders/{tender_id}/documents`<br>`POST /api/v1/companies/{company_id}/tenders/{tender_id}/documents/{document_id}/retry` |
| Requirements | `GET /api/v1/companies/{company_id}/tenders/{tender_id}/requirements`<br>`GET /api/v1/companies/{company_id}/tenders/{tender_id}/verified-requirements`<br>`PATCH /api/v1/companies/{company_id}/tenders/{tender_id}/requirements/{requirement_id}`<br>`POST /api/v1/companies/{company_id}/tenders/{tender_id}/requirements/{requirement_id}/review` |
| Corrigenda | `GET, POST /api/v1/companies/{company_id}/tenders/{tender_id}/corrigenda`<br>`GET /api/v1/companies/{company_id}/tenders/{tender_id}/corrigenda/{document_id}/changes`<br>`PATCH /api/v1/companies/{company_id}/tenders/{tender_id}/corrigenda/{document_id}/changes/{change_id}`<br>`POST /api/v1/companies/{company_id}/tenders/{tender_id}/corrigenda/{document_id}/changes/{change_id}/review`<br>`GET /api/v1/companies/{company_id}/tenders/{tender_id}/latest-requirements`<br>`GET /api/v1/companies/{company_id}/tenders/{tender_id}/requirement-history` |
| Company evidence | `GET, POST /api/v1/companies/{company_id}/documents`<br>`GET /api/v1/companies/{company_id}/verified-evidence`<br>`PATCH /api/v1/companies/{company_id}/evidence/{evidence_id}`<br>`POST /api/v1/companies/{company_id}/evidence/{evidence_id}/review` |
| Assessments | `POST, GET /api/v1/companies/{company_id}/tenders/{tender_id}/assessments`<br>`GET /api/v1/companies/{company_id}/tenders/{tender_id}/assessments/{assessment_id}`<br>`GET /api/v1/companies/{company_id}/tenders/{tender_id}/assessments/{assessment_id}/export` |
| Workflows | `POST, GET /api/v1/companies/{company_id}/tenders/{tender_id}/workflows`<br>`GET /api/v1/companies/{company_id}/tenders/{tender_id}/workflows/{workflow_id}`<br>`POST /api/v1/companies/{company_id}/tenders/{tender_id}/workflows/{workflow_id}/resume`<br>`POST /api/v1/companies/{company_id}/tenders/{tender_id}/workflows/{workflow_id}/retry` |

The OpenAPI document at `/openapi.json` provides exact parameters, payloads,
and response schemas.

## Security and review model

- **Passwordless authentication:** Email OTP challenges are time-limited,
  rate-limited, attempt-limited, and stored using keyed hashes. Bearer session
  tokens are stored as keyed hashes on the server. The browser persists its
  bearer token in `localStorage` for session restoration. Google OAuth uses a
  signed state value; operators supply client credentials and SMTP settings.
- **Company isolation:** A signed-in user receives access only through an
  explicit company membership. Reads check membership; review/write actions
  require reviewer or admin roles; member and company administration requires
  admin.
- **Private source files:** Tender and company PDFs use separate backend storage.
  Downloads pass through authenticated company-scoped routes; files are not
  frontend static assets.
- **Grounded extraction:** Structured output must pass schema and source-page
  validation. Invalid or unsupported passages cannot be presented as verified
  evidence. OCR and model output do not approve records.
- **Human review:** Requirements, amendment decisions, and evidence remain
  pending until approved or rejected. Compliance uses approved records only.
- **Production startup checks:** Production mode rejects the development OTP
  shortcut, default/short auth keys, missing SMTP host/sender, non-HTTPS CORS or
  frontend URLs, and an HTTP Google callback when Google OAuth is configured.
- **Identity scope:** Google OAuth authenticates an account; Google Workspace
  directory provisioning and passkey authentication are not implemented.

This describes implemented controls, not a completed security certification or
independent penetration test. Treat environment files, document volumes,
application databases, backups, and logs as sensitive data.

## Testing and quality checks

Run backend checks from `backend/` with the project virtual environment active:

```powershell
python -m pytest
python -m alembic upgrade head
python -m pip check
```

Run frontend tests and the production build from `frontend/`:

```powershell
npm test
npm run build
```

The repository includes tests for authentication and membership boundaries,
API validation, document and agent behavior, source grounding, migrations,
compliance assessment, and workflow pause/recovery. Test fixtures use isolated
temporary databases. Ollama and Google credentials are not required for the
automated suites.

Suggested manual review scenarios:

1. Upload an original tender; inspect cited pages and approve a requirement.
2. Upload a corrigendum; verify it stays pending until its changes are reviewed
   and only approved wording changes the latest requirement set.
3. Upload a company PDF; inspect, edit, and approve evidence, then confirm a
   compliance assessment cites the approved evidence and tender pages.
4. Pause a workflow for review, restart the API, and confirm the workflow can
   resume from its persisted checkpoint.

## Deployment

The checked-in Compose setup is intended for a single-host staging deployment
or a small private pilot. It uses SQLite and one API instance. Caddy handles
public HTTPS, Nginx serves the frontend and proxies API calls, and Docker volumes
persist the database, PDFs, workflow checkpoints, and optional Ollama model.

### Compose setup

1. Point a DNS hostname at a Linux Docker host and allow inbound ports 80 and
   443.
2. Copy `deploy.env.example` to `deploy.env`; set `APP_DOMAIN` to the hostname
   only, then configure `FRONTEND_APP_URL`, `CORS_ORIGINS`, SMTP credentials,
   and a unique auth key. Generate a key with `openssl rand -hex 32`.
3. Keep `deploy.env` private; it is gitignored. Validate and start the stack:

```sh
cp deploy.env.example deploy.env
docker compose --env-file deploy.env config --quiet
docker compose --env-file deploy.env up -d --build
docker compose --env-file deploy.env ps
```

PowerShell copy command: `Copy-Item deploy.env.example deploy.env`.
The API applies Alembic migrations during startup. Check
`https://<your-domain>/api/v1/health` after startup.

### Google OAuth in deployment

Use the public app origin `https://<your-domain>` as the OAuth client's
JavaScript origin. Configure this exact redirect URI:

```text
https://<your-domain>/api/v1/auth/google/callback
```

Set the matching `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in the deployment
secret configuration. Rotate any OAuth secret shared in chat, tickets, or
source control.

### Optional Ollama profile

Company evidence and corrigendum analysis require Ollama. Start the optional
CPU service and pull the model:

```sh
docker compose --env-file deploy.env --profile llm up -d
docker compose --env-file deploy.env exec ollama ollama pull qwen2.5:3b
```

The initial model download is large and CPU inference can be slow. Without
Ollama, those two workflows fail explicitly; original tender extraction can
still use rule-based analysis.

## Known limitations and production requirements

| Area | Current implementation | Requirement before a larger or availability-critical production deployment |
| --- | --- | --- |
| Database | SQLite by default and in Compose. | Introduce and test a managed multi-instance database path before horizontal scaling; the current documented Compose topology is single-instance. |
| Document storage | Private local filesystem paths persisted by a Docker volume in Compose. | Define access policy, retention, encryption, backup, and restore for the deployment platform. |
| Background work | Persisted job records with FastAPI background-task dispatch. Workflow recovery scans for queued or lease-expired workflows every 10 seconds; workflow leases renew while execution runs. | Use a durable worker/queue architecture for workloads that must survive host/process loss and for independent scaling. |
| Workflow checkpoints | LangGraph SQLite checkpoints in a separate file. | Back up and restore checkpoints together with related application data; test recovery after restore. |
| Observability | JSON application logs, request IDs, and HTTP request timing. | Connect logs, metrics, alerts, and traces to an operator-managed observability service. |
| Model service | Ollama URL is restricted to loopback HTTP; Compose's optional Ollama sidecar shares the API network namespace. | Capacity-plan inference, model storage, upgrades, and resource limits for the target host. |
| Identity and mail | Email OTP with operator-provided SMTP; optional Google OAuth. | Configure and test production sender reputation, OAuth domain settings, credential rotation, and account/member lifecycle. |
| Browser session | Bearer token persisted in browser `localStorage`. | Include this in the XSS threat model; evaluate an `HttpOnly`, `Secure`, `SameSite` cookie session design before broader public exposure. |
| Deployment images | Dockerfiles and Compose services are included. | Pin base/service images to reviewed versions or digests and run the organization's image and dependency scanning before release. |
| Operations | Alembic migrations run at API container startup. | Establish maintenance windows, pre-migration backups, rollback/restore procedures, retention, and an incident owner. |

The Compose configuration does not include managed backups, high availability,
a separate worker service, or a supported multi-replica SQLite topology. Do not
run `docker compose down -v` unless you intend to delete the named data volumes.
Back up the application database, uploaded documents, and workflow checkpoints
together and rehearse restoration.

## Roadmap opportunities

These are operational or product opportunities, not claims about implemented
features:

- A managed database and object-storage adapter with retention controls.
- A durable, independently scalable document-processing worker.
- Deployment-specific metrics, alerts, backup automation, and restore drills.
- A deployment guide for a chosen managed platform with secret-manager examples.
- Additional assessment policies and localization, with source and reviewer
  provenance maintained for each policy.

## Contributing

Contributions are welcome. Before opening a pull request:

1. Open an issue or describe the proposed change and its user impact.
2. Keep changes focused and include or update tests for behavior changes.
3. Add an Alembic migration for schema changes; do not edit an applied
   migration in place.
4. Run the backend tests, frontend tests, TypeScript check, and production build.
5. Update this README when setup, API, configuration, or operational behavior
   changes.

Do not include real credentials, customer documents, databases, logs containing
personal data, or generated model files in a contribution.

## License

No license file is currently present in the repository. Contact the repository
owner about reuse or redistribution until an explicit license is added.

---

<p align="center"><a href="#top">Back to top</a></p>
Here is an edit on an effort to become contributor please show up 
