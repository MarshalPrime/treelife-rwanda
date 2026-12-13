# Development setup

## Tools

- Docker, for PostgreSQL with PostGIS
- Python 3.11
- Node.js 22 or newer
- Git

The database image is `postgis/postgis:16-3.4`. On an Apple Silicon Mac, Docker may run that image with emulation. That is sufficient for local development.

## Database

From the repository root:

```bash
cp .env.example .env
docker compose up -d db
```

`.env.example` is committed. `.env` is not. The copy gives every collaborator the same local database URL, demo passwords, and API address. Python libraries come from `backend/requirements-dev.txt`. Web libraries come from `frontend/package-lock.json` through `npm ci`.

The database listens on `localhost:5433` by default because port `5432` is commonly used by another local PostgreSQL service. User, password, and database name are all `treelife`. This password is only for the local container. Set `POSTGRES_HOST_PORT` in `.env` if you need a different host port; the API container continues to use `db:5432`. When running the API on the host, `DATABASE_URL` must use the matching published host port (for example, `localhost:5433`).

Routing has two settings in the root `.env`:

```dotenv
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
```

The frontend calls `NEXT_PUBLIC_API_URL`; `CORS_ORIGINS` lists trusted browser
origins. Host servers use their native CLIs: `npm run dev` runs `next dev`, and
`make api` runs `uvicorn app.main:app --reload` (port 8000). Next.js starts on 3000
and can try the next available port when no port is explicitly supplied. Uvicorn
does not increment occupied ports automatically.

For explicit ports, run `npm run dev -- --port 3006` and, from `backend/`,
`.venv/bin/uvicorn app.main:app --reload --port 8007`. Set `NEXT_PUBLIC_API_URL`
to the actual API origin and include the actual frontend origin in `CORS_ORIGINS`.
Restart after changing `.env`; no separate host/port environment variables are needed.

Frontend development reads its API URL from the root `.env` ahead of stale shell
values. Backend settings use the root `.env` with normal environment precedence. Production
builds use the deployed `NEXT_PUBLIC_API_URL` (currently `/` for the Firebase
proxy), and the backend uses its runtime `CORS_ORIGINS`. Only the public URL goes
into the browser bundle. `make docker` derives Docker's published ports from
the API URL and first local CORS origin; container ports remain 8000 and 3000.
This Docker-only helper does not control native host startup. Database and storage
settings remain separate from these two routing settings.

## API

```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements-dev.txt
cd backend
.venv/bin/alembic upgrade head
.venv/bin/python -m app.seed
.venv/bin/uvicorn app.main:app --reload
```

`alembic upgrade head` creates the tables and the PostGIS extension. The seed is idempotent. Running it again does not duplicate the demonstration rows.

Open `http://localhost:8000/docs`.

## Web

```bash
cd frontend
npm ci
npm run dev
```

Open `http://localhost:3000`. The browser calls `NEXT_PUBLIC_API_URL` from the root `.env`.

The tree and site forms include a map. Current location, a click, a dragged pin, or a place search fills latitude and longitude. The map and the search use OpenStreetMap, so no map key is required. The coordinates can still be typed.

Sign in with `officer@demo.treelife.local` and `demo-officer-pass1`, or with `farmer@demo.treelife.local` and `demo-farmer-pass1`, after seeding.

## Tests

The API tests need the database container.

Run them against a separate database so the fixture cleanup cannot touch development data:

Create the isolated database once:

```bash
docker compose exec db createdb -U treelife treelife_dashboard_test
```

The test suite refuses to run when the database name does not end in `_test`.

```bash
cd backend
.venv/bin/ruff check .
.venv/bin/ruff format --check .
DATABASE_URL=postgresql+psycopg://treelife:treelife@localhost:5433/treelife_dashboard_test .venv/bin/pytest
```

```bash
cd frontend
npm test
npm run typecheck
npm run lint
npm run build
```

Smoke test, with the API already running:

```bash
python3 tests/smoke.py
```

## Full stack in Docker

Authenticate once with `gcloud auth application-default login`, then run:

```bash
make docker
```

The launcher supplies derived port bindings to Compose without extra environment
variables or persistent generated files. Direct `docker compose up` does not publish
API/web ports; use `make docker` for the complete stack.

Compose starts the database, applies migrations, seeds synthetic records only
when `SEED_DEMO_DATA=true`, and starts the web app after the API is healthy. It
uses the same project, bucket, prefix, CORS and public API address from `.env`.
Stop host-based servers first if they use the same configured ports.

The API mounts your standard local ADC file read-only at `/run/google/adc.json`.
Set `GCP_ADC_FILE` in `.env` if the host file is elsewhere. A missing file fails
startup instead of creating an empty credentials directory. Credentials and
backend secrets are never copied into the images or passed to the frontend.
Cloud Run continues to use its runtime service account; this mount is local to
Compose.

To stop the stack, use `docker compose down`; it preserves the database volume.
Use `docker compose run --rm` for disposable checks so their containers are
removed automatically. Day-to-day development can still use the database in
Docker and `make api` / `make web` on the host.

## Configuration files

- `.env.example` documents supported local settings; `.env` holds your actual values.
- Do not commit `.env`.
- Set `APP_ENV=production` only with a real `SECRET_KEY` and `SEED_DEMO_DATA=false`.

## Assistant

Set `GEMINI_API_KEY` in the root `.env`. The model defaults to `chat_model` in `backend/app/core/config.py`; optionally set `CHAT_MODEL` locally to override it. Restart the backend, sign in with a seeded demo account, and send a chat message to verify a real provider response. No credentials are required on the frontend. Unit tests mock provider calls and do not replace this end-to-end check.

Production uses the same setting names, injected as runtime environment variables and Secret Manager bindings. Never upload the development `.env` to production. Production CORS, token lifetime and upload paths are supplied by the deployment workflow/script; migrations require only `DATABASE_URL`. The deployment script binds `GEMINI_API_KEY` directly to `treelife-gemini-key:latest`; no Gemini GitHub variables are required. The model uses the same fallback in `config.py`. Cloud Run reads the secret when an instance starts; roll out a new revision after rotating the key to update all instances.

## Upload storage

Local and production use the same private Cloud Storage API and location settings:

```dotenv
GCP_PROJECT_ID=treelife-516811
UPLOAD_BUCKET=treelife-516811-uploads
UPLOAD_PREFIX=tree-uploads
```

Cloud Storage creates the `tree-uploads/` prefix automatically on the first upload.
The bucket is provisioned once in the designated project. There is no photo
directory to create inside the application container, and no filesystem mount.
Existing objects outside the prefix remain readable through legacy database references.

Locally, run `gcloud auth application-default login` as the company account with
bucket access. Cloud Run uses its attached runtime identity. Both run the same
code; no static service-account keys are needed. Restart the backend after editing
`.env`. Tests use an in-memory bucket and never write to the real bucket.

For Docker, the ADC mount is already configured in Compose; see the full-stack
instructions above. The host-based `make api` command uses standard local ADC directly.
