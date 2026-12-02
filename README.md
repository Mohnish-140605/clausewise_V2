# ClauseWise

ClauseWise is a company-scoped workspace for tender analysis, evidence review,
corrigendum history, and explainable compliance assessment. Uploaded source
files remain in private backend storage. Extracted requirements and evidence
retain source wording and page references for human review.

## Capabilities

- Email one-time-code authentication and optional Google OAuth.
- Company memberships with admin, reviewer, and viewer roles.
- Tender and company PDF upload, extraction, review, and retry workflows.
- Versioned corrigendum decisions and approved requirement history.
- Compliance assessments based on approved requirements and approved evidence.
- Resumable tender-to-compliance workflows with review checkpoints.
- Local OCR for scanned pages and optional local Ollama extraction.

The assessment engine uses deterministic comparisons where supported. Results
that lack sufficient evidence or need judgment are marked for review; the app
does not treat an LLM response as an eligibility decision.

## Requirements

- Python 3.12
- Node.js 22.12 or newer in the 22.x line
- npm
- Docker Engine and the Compose plugin for container deployment

## Local development

Create local environment files from the examples if you need to change defaults:

```powershell
Copy-Item backend/.env.example backend/.env
Copy-Item frontend/.env.example frontend/.env.local
```

Start the API from `backend/`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
python -m alembic upgrade head
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8765
```

In another terminal, start the frontend from `frontend/`:

```powershell
npm ci
npm run dev
```

Open <http://localhost:5173>. The API is at <http://127.0.0.1:8765/api/v1>,
interactive API documentation is at <http://127.0.0.1:8765/docs>, and health is
at <http://127.0.0.1:8765/api/v1/health>.

The local configuration uses SQLite and enables development OTP responses.
Those defaults are for local development only. Do not expose a development
server to untrusted users.

## Configuration

Backend settings are read from environment variables and, for local development,
`backend/.env`. See [backend/.env.example](backend/.env.example). Frontend
settings are built from `VITE_*` variables; see
[frontend/.env.example](frontend/.env.example).

Production mode requires all of the following:

- `ENVIRONMENT=production`
- A unique `AUTH_SECRET_KEY` of at least 32 characters
- `AUTH_EXPOSE_DEV_OTP=false`
- SMTP host and sender configuration for email OTP delivery
- An HTTPS `FRONTEND_APP_URL` and HTTPS entries in `CORS_ORIGINS`
- An HTTPS `GOOGLE_REDIRECT_URI` when both Google OAuth credentials are set

The API rejects production startup when these requirements are not met. Never
commit environment files, OAuth secrets, SMTP credentials, or production data.
Rotate credentials that have been shared or exposed.

### Extraction providers

Original tender analysis uses deterministic text rules by default. Scanned PDF
pages are OCR-processed locally with RapidOCR and CPU ONNX Runtime. Company
evidence and corrigendum extraction require a local Ollama service and fail
explicitly when it is unavailable; they do not fall back to unverified output.
The default model is `qwen2.5:3b`. Configure `OLLAMA_URL`, `OLLAMA_MODEL`, and
`OLLAMA_TIMEOUT_SECONDS` in the backend environment. Ollama URLs are restricted
to loopback HTTP endpoints.

## Docker deployment

The Compose setup provides a **single-host staging or small private-pilot
deployment**. It runs one API instance with SQLite, serves the frontend behind
Caddy, and obtains HTTPS certificates for the configured domain. SQLite data,
uploaded documents, workflow checkpoints, and optional Ollama models use named
Docker volumes.

This is not a highly available or horizontally scalable architecture. Document
and workflow jobs execute in the API process, and SQLite is single-instance
storage. Before serving a larger or availability-critical production workload,
provide a managed database, durable worker queue, shared object storage,
centralized monitoring, and tested backup/restore procedures. The current
Compose setup does not provide managed backups.

### Prerequisites

- A Linux Docker host with Docker Compose.
- A public DNS name pointing to that host.
- Inbound TCP ports 80 and 443 available for Caddy's HTTPS certificate flow.
- Working SMTP credentials for email OTP sign-in.

### Configure and start

Copy `deploy.env.example` to `deploy.env` and edit every example value. Set
`APP_DOMAIN` to the hostname only (no scheme or path), set `FRONTEND_APP_URL`
to `https://<your-domain>`, and set `CORS_ORIGINS` to a JSON list containing
that exact origin. Generate a new session secret with `openssl rand -hex 32`.
The deployment environment file is gitignored and must be kept private.

```sh
cp deploy.env.example deploy.env
# Edit deploy.env and replace all example values.
docker compose --env-file deploy.env config --quiet
docker compose --env-file deploy.env up -d --build
docker compose --env-file deploy.env ps
docker compose --env-file deploy.env logs -f api
```

PowerShell users can copy the example with:

```powershell
Copy-Item deploy.env.example deploy.env
```

Do not start the service until the generated key, SMTP settings, hostname, and
HTTPS URLs are configured. The API applies Alembic migrations at container
startup. Back up the persistent data before deploying a new revision that may
include schema migrations.

### Google OAuth

Google sign-in is optional. Configure the OAuth Web client with this authorized
JavaScript origin:

```text
https://<your-domain>
```

Use this exact authorized redirect URI:

```text
https://<your-domain>/api/v1/auth/google/callback
```

Set the matching `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `deploy.env`.
Store the secret in the host's secret manager when available. Rotate any client
secret that has been exposed.

### Optional Ollama service

Company evidence and corrigendum extraction need Ollama. To start its optional
CPU container and download the configured model:

```sh
docker compose --env-file deploy.env --profile llm up -d
docker compose --env-file deploy.env exec ollama ollama pull qwen2.5:3b
```

The initial model download is large and CPU inference may be slow. Without this
profile, original tender analysis can use deterministic rules, but evidence and
corrigendum extraction will fail until Ollama is available. The model is stored
in the `ollama_data` volume.

### Health, updates, and data

The health endpoint is `https://<your-domain>/api/v1/health` and should return
`{"status":"ok"}`. Check `docker compose ps` and service logs when a container
is unhealthy. Before updates, back up the `clausewise_data` volume and verify
your restore process. Pull the intended code revision, then rebuild and restart:

```sh
git pull
docker compose --env-file deploy.env up -d --build
docker compose --env-file deploy.env ps
```

Do not run `docker compose down -v` unless you intend to permanently delete the
named data volumes. Back up the database, uploaded documents, and workflow
checkpoints together so their records remain consistent.

## API and data handling

All API routes are under `/api/v1`; the OpenAPI UI is available at `/docs`.
Company-scoped routes require a valid session and company membership. Viewers
can read, reviewers and admins can upload/review, and company/member management
requires an admin. Signing in does not grant access to existing companies; a
user must be added as a member.

The default database is `backend/clausewise.db`. Local uploaded files are stored
under `backend/var/tender_documents` and `backend/var/company_documents`;
workflow checkpoints are stored separately at
`backend/var/workflow_checkpoints.sqlite`. In the Compose deployment, these
paths are under the persistent data volume. PDF uploads are limited to 25 MiB
and 500 pages by default; configure `TENDER_UPLOAD_MAX_BYTES` and
`TENDER_PDF_MAX_PAGES` to change those limits.

Original requirements, corrigendum changes, and company evidence remain pending
until a person reviews them. Compliance assessments use only approved records
and preserve source wording, document names, and page references. Workflow runs
pause for human decisions and can be resumed or retried from the workspace.

## Development checks

Run the backend checks from `backend/`:

```sh
python -m pytest
python -m alembic upgrade head
python -m pip check
```

Run frontend checks from `frontend/`:

```sh
npm test
npm run build
```

Database schema changes must be made through Alembic migrations. Tests use
isolated temporary databases and do not require live Google OAuth or Ollama
services.
