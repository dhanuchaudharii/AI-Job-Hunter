# AI Job Hunter

AI Job Hunter is a human-approved job search and application assistant. The backend uses FastAPI, SQLAlchemy, and PostgreSQL; the dashboard uses Streamlit. Private API routes require a local authenticated account. Application and email submission remain out of scope.

## Requirements

- Windows 10 or newer
- Python 3.11 or newer
- PostgreSQL 14 or newer

## Windows setup (PowerShell)

From this project folder:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Edit `.env` and set `DATABASE_URL` to your local PostgreSQL connection string. Generate a fresh Fernet key with:

```powershell
.\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Place the generated value in `DATA_ENCRYPTION_KEY`. Keep `.env` and the key backed up securely; encrypted resumes and contact data cannot be recovered without it. Do not commit `.env`. The default CORS origins are limited to Streamlit on localhost. Add only trusted frontend origins, separated by commas.

Generate a separate signing secret and set `JWT_SECRET_KEY` in `.env`:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

After explicitly applying the reviewed Alembic migrations, create the first account locally (there is no public registration endpoint):

```powershell
.\.venv\Scripts\python.exe -m app.cli create-user
```

The command prompts for the email and password without putting the password in shell history. Token endpoint: `POST /api/v1/auth/token` using OAuth2 form fields `username` (email) and `password`. Use the token as `Authorization: Bearer <token>`.

## Resume upload and analysis

Original PDF and DOCX files are encrypted at rest and retained as uploaded. Resume analysis reads a selected original version and stores extracted text, evidence-backed skills, and text from explicit education, project, and experience sections in encrypted database columns. Extracted items remain unverified; ambiguous items are marked `needs_review`. The parser does not infer missing qualifications or rewrite resume files.

After applying the reviewed schema revisions, authenticated API clients can analyze an uploaded version with `POST /api/v1/resumes/{resume_id}/versions/{version_id}/analyze` and retrieve it with `GET /api/v1/resumes/{resume_id}/versions/{version_id}/analysis`. This module does not generate customized resumes.

## Start the API

```powershell
uvicorn app.api.main:app --reload
```

- Liveness check: <http://127.0.0.1:8000/health/live>
- Readiness check (database, encryption, JWT configuration): <http://127.0.0.1:8000/health/ready>
- OpenAPI docs: <http://127.0.0.1:8000/docs>

`/health/live` reports that the process is running. `/health/ready` checks database connectivity and required encryption and token-signing configuration; it returns only a generic readiness status.

## Database migrations

Alembic reads `DATABASE_URL` from the environment or `.env`. Review the migration SQL and target database before applying schema revisions with `alembic upgrade head`. Migrations are never run automatically.

Revision `0009_company_source_registry` adds the persistent `company_sources` catalog. New records default to inactive and verification-required; database constraints prevent unverified or manual sources from being marked as automated. The authenticated source-management APIs and Company Sources dashboard use this registry. Review and apply migrations manually; this application never runs them automatically.

## Standalone job discovery scheduler (Windows)

The scheduler runs as a separate worker process and is not started by FastAPI. It schedules non-deleted preferences that have enabled sources and a configured public board target. `enabled_sources` values must match available source keys (`greenhouse` or `lever`); deleted preferences and preferences with no enabled sources are skipped. The preference interval is clamped to the database policy range of 60 to 10,080 minutes.

Add public board identifiers and display company names to `.env`, for example:

```dotenv
JOB_DISCOVERY_WORKER_ENABLED=true
JOB_DISCOVERY_TARGETS_JSON={"greenhouse":[{"target":"example-board","company_name":"Example Inc"}],"lever":[{"target":"example-site","company_name":"Example Inc"}]}
```

The target map is shared worker configuration; each preference's `enabled_sources` determines which configured sources are used. An empty map (`{}`) means the worker has no targets and will not schedule discovery for those preferences. Targets must also match an active, verified automated company-source record in PostgreSQL. Owners create and verify records through `/api/v1/company-sources`, then enable automation and activate them; manual sources remain outside adapters. Replace the illustrative values above only with verified public Greenhouse board tokens or Lever site names; the application does not discover or invent identifiers. The dashboard's one-off discovery form accepts a target and company name for each selected source, but discovery uses the canonical company name from the verified registry record. The worker records each attempt in discovery history and retries only errors marked temporary, with a bounded exponential backoff. Run one worker instance; PostgreSQL advisory locks and per-preference scheduler limits prevent duplicate concurrent runs.

Greenhouse targets are the board tokens in public board URLs such as `boards.greenhouse.io/<board-token>`; the adapter substitutes that token into Greenhouse's public `boards-api.greenhouse.io/v1/boards/<board-token>/jobs` endpoint. Lever targets are the site names in public URLs such as `jobs.lever.co/<site-name>`; the adapter uses Lever's public `api.lever.co/v0/postings/<site-name>` endpoint. Enter only the verified token or site name, not the full URL or credentials.

The worker requires the database schema revisions to be reviewed and applied first. Start it separately from FastAPI in its own PowerShell window:

```powershell
.\.venv\Scripts\python.exe -m app.worker
```

Stop the worker with **Ctrl+C**. To disable it, set `JOB_DISCOVERY_WORKER_ENABLED=false` in `.env` and restart the process.

## Preference-based job matching

After a discovery run, active preferences with at least one enabled source are evaluated for that authenticated user's original resume versions. A preference is evaluated only against jobs from sources enabled in that preference. Candidate profiles created through the API are owned by the authenticated account; legacy candidate profiles remain unassigned until an administrator explicitly maps them. Match rows are scoped to user, resume version, and job. Confirmed, uncertain, and excluded results keep criterion-level reasons in `score_breakdown`; missing job details are recorded as unknown and never count as a match.

The displayed score is a deterministic **preference-fit percentage**, not an AI score or a resume-skill match: `100 × matched configured criteria ÷ configured criteria`. Unknown and mismatched criteria count as not matched. When a user has multiple active preferences, the stored overall status is confirmed if any preference is confirmed, otherwise uncertain if any is uncertain, otherwise excluded; the score is the highest per-preference score. Reasons for each preference remain available in the breakdown. This calculation does not assess candidate skills or rank job quality.

## Streamlit job discovery dashboard (Windows)

Set `API_BASE_URL` in `.env` if FastAPI is not using `http://127.0.0.1:8000`. Start the backend in one PowerShell window:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.api.main:app --reload
```

Start the dashboard in a second window from the project folder:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app\dashboard\streamlit_app.py
```

Open the local Streamlit URL shown in the terminal (usually <http://localhost:8501>) and sign in with the account created by the local CLI. The dashboard stores the bearer token only in the Streamlit server session and uses the authenticated API for preferences, discovery, history, user-scoped matches, and company source management. Manual discovery only offers automated adapters enabled in the selected preference and asks for their public board/site identifiers. The current dashboard does not yet expose candidate profile/resume management, application tracking, approval queue, recruiter contacts, email drafts, or settings screens. The API has some of these workflows, but no external application submission or email sending is implemented. The dashboard does not start the scheduler or modify resumes.

The dashboard expects the reviewed database migrations to have been applied manually. In particular, migration `0007_user_job_matches` adds the user-scoped match data used by the matches feed; this application does not run migrations automatically.

## Tests

Run the basic test suite from the project folder:

```powershell
python -m pytest
```
