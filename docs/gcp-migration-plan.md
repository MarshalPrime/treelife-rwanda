# Vercel to GCP migration plan

Research date: 5 December 2026. Status: researched proposal; no cloud resources, deployments, credentials, or DNS have been changed.

Target administrator: `bosco.kalinijabo@ejolabs.com`. Production frontend: `https://treelife.ejolabs.com` (the trailing dot is omitted in application URLs).

## Implementation progress

Repository preparation has started: API startup/request migrations and destructive bootstrap were removed; production demo seeding is blocked; Cloud Run build/migration/deployment automation, a private GCS upload adapter, GitHub OIDC workflow, and Firebase App Hosting configuration were added. See [deployment instructions](../deploy/gcp/README.md). The inventory and requirement tables below describe the pre-migration baseline; cloud provisioning, secret values, data imports, GitHub identity binding, and live acceptance are still pending.

Firebase frontend deployment is now configured through GitHub Actions source
uploads to `treelife-web`. A Next.js server proxy authenticates to the private
Cloud Run API; the historical direct-browser API recommendation below is superseded
by that implementation. Uploads now use the Cloud Storage client with `GCP_PROJECT_ID`,
`UPLOAD_BUCKET` and `UPLOAD_PREFIX`; filesystem/FUSE settings in the historical
inventory below are superseded too. See the deployment instructions for current settings.

## Recommendation

Use **Firebase App Hosting for Next.js**, **Cloud Run for FastAPI**, **Cloud SQL for PostgreSQL with PostGIS**, **Cloud Storage for uploaded files**, and **Secret Manager for server secrets**. Keep the existing relational data model and application roles. Hosting on Firebase does not require adopting Firestore or Firebase Authentication.

Propose separate production and staging GCP projects, each with Firebase enabled. Project IDs must be confirmed or created; `treelife-prod` and `treelife-staging` are illustrative names, not verified available IDs. Place projects within the Ejo Labs organization/folder if available, with the requested account as an administrator and an organization-controlled recovery administrator/group. A Google login, GCP project, and billing account are separate resources.

```mermaid
flowchart LR
    Browser[User browser] --> Web[treelife.ejolabs.com: Firebase App Hosting]
    Browser --> API[Cloud Run: FastAPI HTTPS API]
    Web --> Geo[Geocoding provider]
    API --> DB[Cloud SQL: PostgreSQL and PostGIS]
    API --> Files[Private Cloud Storage uploads]
    API --> Secrets[Secret Manager]
    API --> AI[Google-hosted Gemini endpoint]
    GitHub[GitHub: tested release] --> Web
    GitHub --> Deploy[OIDC deployment workflow]
    Deploy --> Images[Artifact Registry]
    Images --> API
    Deploy --> Migrate[Cloud Run migration job]
    Migrate --> DB
```

Browser API calls should initially use the generated HTTPS Cloud Run service URL directly. Set that exact URL at frontend build time. An optional `api.treelife.ejolabs.com` requires a separately designed supported HTTPS frontend, certificate, and DNS configuration; it is not needed to launch. Long-lived dashboard streams should go directly to the API rather than through a classic Firebase Hosting rewrite, which has a 60-second timeout. [Firebase Hosting dynamic-content limits](https://firebase.google.com/docs/hosting/serverless-overview)

Proposed initial region: `europe-west4` (Netherlands), an available App Hosting region, with the API, database, uploads, and image repository colocated. This is a working choice, pending Rwanda latency measurements and the project's data-location requirements. App Hosting's CDN distributes cached content globally; choosing a European origin does not mean every copy or log stays only in that region. [App Hosting architecture and locations](https://firebase.google.com/docs/app-hosting/about-app-hosting)

## What the repository establishes

| Area | Observed implementation | Migration implication |
| --- | --- | --- |
| Web | Next.js `^16.4.5`, lockfile resolves `16.4.5`; React 19; Node 22 Docker image; standalone output | Preserve a Next.js server. Prove App Hosting adapter compatibility in staging. |
| Server routes | `frontend/src/app/api/geocode/route.ts` uses `force-dynamic`; `[id]` pages exist | A static export is not a drop-in replacement. |
| Browser API | `frontend/src/lib/api.ts` and `dashboard-stream.ts` use `NEXT_PUBLIC_API_URL` plus `/api/v1` | Supply an HTTPS origin without `/api/v1` or a trailing slash; rebuild when it changes. |
| API | Python 3.11, FastAPI, SQLAlchemy, psycopg 3, GeoAlchemy2, Alembic | Existing container is a useful starting point for Cloud Run. |
| Database | Local PostgreSQL 16/PostGIS 3.4; 23 Alembic migration files through `0023_harvest_interests` | Confirm actual source versions and migration revision before selecting destination. |
| Hosted DB | `core/config.py` has Neon URL normalization and `POSTGRES_URL*` fallbacks; `db/session.py` uses `NullPool` for nonlocal DBs | Refactor provider-specific connection behavior and explicitly budget connections. This does not prove production is on Neon. |
| DB bootstrap | `db/bootstrap.py` migrates on startup/first DB request, can drop `public` on duplicate-schema errors, and calls `seed(allow_production=True)` | Critical production blocker; see requirements below. |
| Files | Profile photos, carbon documents, and measurement photos use local `Path` reads/writes; API serves `FileResponse` | Implement durable object storage and transfer existing bytes separately from SQL. |
| Login | Existing bcrypt password hashes, JWTs, roles, and token in browser `sessionStorage` | Preserve accounts and permissions; changing web origin requires sign-in again. |
| Live dashboard | SSE, process-local notification hub, DB polling every 5 seconds, heartbeat every 15 seconds | Cross-instance convergence already has a polling path; verify it under load and rollout. |
| Assistant | API-key based OpenAI-compatible client; Gemini Developer API URL or an alternate provider | Confirm production provider/model. Moving inference to project-scoped Google Cloud requires authentication/code work. |
| External maps | OpenStreetMap tiles/Nominatim; Esri imagery | Inventory terms, quotas, attribution, and availability independently of the hosting move. |
| CI | `.github/workflows/ci.yml` runs checks, but has no GCP deployment | Add release deployment and migration orchestration. |

No Firebase/GCP configuration, tracked Vercel configuration, or local Vercel project metadata was found in the repository. The README's statement that this app has not been deployed conflicts with the stated existing Vercel deployment; treat deployed configuration as authoritative once inspected. No production account inventory or DNS records were verified. Local DNS queries were unavailable in this sandbox. `gcloud`, `firebase`, and `vercel` were not found on the current shell PATH.

## Mandatory application changes before migration

| Priority | Requirement | Completion evidence |
| --- | --- | --- |
| P0 | Remove destructive hosted bootstrap, request-time migrations, and production demo seeding from `backend/app/db/bootstrap.py`, `db/session.py`, and `main.py` | Duplicate-schema errors fail safely; API startup/requests never drop schemas, migrate, or create demo accounts. Setting `SEED_DEMO_DATA=false` alone does not fix the bootstrap. |
| P0 | Remove `alembic upgrade head` and seeding from the API Docker startup command | A separately authorized, serialized Cloud Run Job runs migrations once per release. API container only starts the server. |
| P0 | Split DB identities: migration/schema owner versus runtime CRUD user | API user cannot drop schemas, create extensions, or run DDL. Create PostGIS with the provisioning/migration identity before runtime. |
| P0 | Replace local upload storage in `services/profile_photo.py`, `services/carbon.py`, and file-serving routes | All three file classes survive restarts and are readable from another API instance, with existing access checks preserved. |
| P0 | Add explicit Cloud SQL connection settings; remove obsolete Neon env fallbacks | API and migration job connect to the intended Cloud SQL DB; no fallback to localhost or the old provider. Test URL parsing/SSL behavior with the chosen transport. |
| P0 | Make migration failure stop release promotion | A failed migration leaves the previous API release serving; no swallowed database setup errors. |
| P1 | Add lightweight liveness/startup probes distinct from database readiness | Existing `/api/v1/health` queries DB/PostGIS. Liveness must not cause restart storms during a DB outage. |
| P1 | Pin reproducible Python dependencies and constrain supported Node runtime | Clean rebuild reproduces tested versions; add Node `engines` consistent with App Hosting runtime. Current Python requirements are lower bounds only. |
| P1 | Add `.dockerignore` files and review image build contexts | No `.env`, dumps, local upload directories, `.venv`, caches, or credentials in images. |
| P1 | Review session hardening, abuse limits, and production account provisioning | Strong JWT key, no usable demo credentials, tested role boundaries, controlled administrator setup, limits on login/upload/assistant endpoints. |

The README already recommends a hardened cookie session. Plan that as a deliberate auth change with CSRF protection and cross-origin cookie testing, or explicitly record acceptance of the existing bearer-token design for the migration. Firebase Authentication would require its own user/role migration and is not included in this hosting plan.

## Account, billing, IAM, and APIs

Before provisioning, verify the requested Google identity can access the Ejo Labs organization, target project(s), linked billing account, Firebase console, repository, and domain provider. Organization policies must permit the public frontend/API design, service locations, service-account impersonation, and GitHub federation.

Required API inventory to validate during infrastructure setup:

| Purpose | APIs |
| --- | --- |
| Firebase control plane | `firebase.googleapis.com`, `firebaseapphosting.googleapis.com` |
| Runtime/build/images/source connection | `run.googleapis.com`, `cloudbuild.googleapis.com`, `artifactregistry.googleapis.com`, `developerconnect.googleapis.com` |
| Data and secrets | `sqladmin.googleapis.com`, `storage.googleapis.com`, `secretmanager.googleapis.com` |
| Identity and federation | `iam.googleapis.com`, `iamcredentials.googleapis.com`, `sts.googleapis.com`, `serviceusage.googleapis.com` |
| Operations | `logging.googleapis.com`, `monitoring.googleapis.com` |
| Conditional | `compute.googleapis.com` and `servicenetworking.googleapis.com` for private networking; `aiplatform.googleapis.com` for project-scoped model inference; `dns.googleapis.com` only if using Cloud DNS |

Use a linked billing account and Firebase Blaze plan. App Hosting is paid infrastructure with no-cost allowances, not a guarantee of zero cost. [App Hosting billing](https://firebase.google.com/docs/app-hosting/costs)

Separate identities and grant resource-scoped permissions:

- **Human provisioning administrator:** project creation/selection, billing linkage, API enablement, resource provisioning, IAM, and App Hosting setup. Obtain organization/billing administrator assistance where the account lacks these permissions. Avoid using broad Owner permissions for workloads.
- **API runtime service account:** Cloud SQL Client (`roles/cloudsql.client`), Secret Accessor on specific secrets, and Storage Object User on the upload bucket(s). Add model invocation rights only if used. IAM Cloud SQL access does not replace database SQL grants.
- **Migration service account:** Cloud SQL Client, access to the migration DB credential, and a separate SQL identity allowed to migrate; no routine upload or model privileges.
- **Build/deployment identity:** image push rights on the selected Artifact Registry repository; Cloud Run deployment rights; Service Account User only on approved runtime/job identities. Changing public-access IAM requires separate provisioning permissions. Google's container deployment baseline includes Run Developer, Artifact Registry Reader, and Service Account User; building/pushing needs additional rights. [Cloud Run IAM](https://docs.cloud.google.com/run/docs/reference/iam/roles)
- **App Hosting identities:** use App Hosting's managed service agents and appropriate App Hosting administrative role for setup. Do not copy backend data/secret privileges to the frontend. [Firebase product roles](https://firebase.google.com/docs/projects/iam/roles-predefined-product)
- **GitHub:** OIDC Workload Identity Federation restricted to the exact repository and approved branch/environment. Use short-lived credentials and protected production environments. [Google deployment federation](https://docs.cloud.google.com/iam/docs/workload-identity-federation-with-deployment-pipelines)

Manage secrets through Secret Manager references, preferably pinned versions per release, and retain a tested rotation process. Do not export secrets into the migration document, frontend bundle, image, or workflow logs. [Cloud Run secrets](https://docs.cloud.google.com/run/docs/configuring/services/secrets)

## Frontend and domain requirements

1. Connect the verified repository `MarshalPrime/treelife-rwanda` to App Hosting with app root `frontend/`, its committed lockfile, and a controlled release branch. GitHub app access must include that repository. [App Hosting monorepos](https://firebase.google.com/docs/app-hosting/monorepos)
2. Select Node 22 consistently in the app manifest and runtime, and run a clean App Hosting build. The current framework documentation lists Next.js support starting at 13.5, but newer releases may be preview and the displayed active schedule does not establish active support for 16.4.5. Treat the exact locked version as a compatibility gate. If it fails, investigate the supported adapter/release; alternatively deploy the existing standalone Next container on Cloud Run behind Firebase Hosting, with explicit timeout/caching tests. Do not downgrade blindly. [Framework support](https://firebase.google.com/docs/app-hosting/frameworks-tooling)
3. Add `frontend/apphosting.yaml` and environment overrides as needed. Define `NEXT_PUBLIC_API_URL` for the build and runtime, initial resource/scaling settings, and no backend secrets. Console environment overrides must be audited because they take precedence over file settings. [App Hosting configuration](https://firebase.google.com/docs/app-hosting/configure)
4. Verify `/`, login, registration, a nested dynamic record URL, a hard refresh, map rendering, geocoding, static assets, and uploads against the staging API.
5. Add `treelife.ejolabs.com` as a custom domain to the production App Hosting backend. Use the exact ownership/routing records the Firebase wizard supplies; do not guess an IP or CNAME. Capture existing records and TTLs, reduce TTL ahead of the change, and check CAA restrictions. Allow time for DNS propagation and certificate issuance, potentially up to 24 hours. Resolve conflicting old routing records only for this subdomain; preserve unrelated apex/MX/TXT records. [Custom domains and TLS](https://firebase.google.com/docs/app-hosting/custom-domain)
6. Configure `CORS_ORIGINS=https://treelife.ejolabs.com` on production API, plus only explicitly needed production origins. Staging uses its own origins. Test authenticated preflight, file upload/download, errors, and SSE. CORS is not an authorization control.

## API, networking, and scaling requirements

Cloud Run must receive a Linux-compatible image that listens on `0.0.0.0` and its configured port. The current API listens on 8000, so configure Cloud Run's port to 8000 or change the server command to use injected `PORT`. Build the image for a Cloud Run supported architecture rather than assuming a local Apple Silicon build is deployable. Local writable files are ephemeral and consume memory. [Container contract](https://docs.cloud.google.com/run/docs/container-contract)

For the first deployment, use Cloud Run's Cloud SQL integration with a Unix socket and the API's psycopg driver. Confirm the instance connection name (`PROJECT:REGION:INSTANCE`), socket path, DB name, URL-escaped credentials, and runtime service-account grants. The integration provides encrypted transport without opening PostgreSQL to arbitrary source addresses. If organization policy requires a private-only DB, use private IP and configured VPC egress/networking instead. Select one verified connection method for both the API and migration job. [Cloud Run to Cloud SQL](https://docs.cloud.google.com/sql/docs/postgres/connect-run)

The browser sends TreeLife JWTs, not Google IAM identity tokens. For direct browser calls, permit public Cloud Run invocation under the applicable organization policy and retain FastAPI authentication/authorization on protected routes. If policy forbids public invocation, design a server-side authenticated proxy or approved ingress layer before launch. Do not expose a credential to the browser to bypass this.

Proposed staging starting values, subject to load tests: API 1 vCPU/1 GiB, concurrency 20, minimum instances 0, maximum instances 3; frontend maximum instances 3 with minimum 0. Tune before production. Long-lived SSE requests consume concurrency and billable runtime even when little changes. Set a deliberate request timeout (for example 900 seconds) and verify reconnect after timeout/revision replacement. Cloud Run's default is 300 seconds, maximum 3600 seconds. [Request timeout](https://docs.cloud.google.com/run/docs/configuring/request-timeout)

Keep the existing DB polling fallback for multi-instance dashboard updates; the in-process hub only immediately notifies streams in its own process. Test two API instances, dropped streams, token expiry, slow DB responses, and many open dashboards. Measure repeated inventory scans every five seconds before increasing scale. Pub/Sub or another shared notification design is a later optimization if measurements justify it.

Introduce explicit connection-pool limits or validate `NullPool` at expected load. Budget total connections across all API instances, overlapping revisions, migration jobs, and operational sessions against Cloud SQL limits. Monitor SQL latency, saturation, memory, and connection churn; do not size the DB solely by HTTP request volume.

## Database and file migration

Cloud SQL supports PostGIS, but supported extension versions depend on PostgreSQL version. Choose the destination after recording the source PostgreSQL major version, installed extensions/versions, collation, DB size, row counts, Alembic revision, sequences, and spatial indexes. PostgreSQL 16 is the local baseline, not a confirmed production version. [Cloud SQL extensions](https://docs.cloud.google.com/sql/docs/postgres/extensions)

For a small database with an agreed write outage, rehearse a logical dump/restore. Use a compatible `pg_dump` client and an explicit format: custom format restored by `pg_restore`, or plain SQL imported by `psql`/Cloud SQL import. Review ownership, ACLs, source roles, and extension statements for Cloud SQL compatibility; do not import provider superuser grants. Verify restore into an isolated destination, then run only required forward migrations once. [Cloud SQL import/export](https://docs.cloud.google.com/sql/docs/postgres/import-export/import-export-dmp)

If the measured dump/restore window is too long, assess Database Migration Service/logical replication only after checking source-provider replication privileges and extension/schema support. Zero downtime is not assumed.

Create private regional Cloud Storage bucket(s), with uniform bucket-level access and public access prevention, separating profiles from carbon evidence by bucket or object prefix. Add a storage adapter using the Cloud Storage client and workload identity. Preserve deterministic object mappings for user/document/measurement UUIDs and extensions, content types, original filenames, current 2 MiB photo and 5 MiB document limits, deletion behavior, and application authorization. Prefer authenticated API streaming initially; use short-lived signed URLs only after reviewing their access and expiration behavior. [Storage access control](https://docs.cloud.google.com/storage/docs/access-control/iam)

Copy every existing upload from its actual durable source. Compare object counts, byte sizes, and hashes against a manifest, and test files referenced by DB rows. A SQL dump does not contain these files. If current uploads exist only on ephemeral Vercel/local runtime disks, recovery must be established before declaring the migration complete. Upload storage IAM is enforced by the API service account; existing FastAPI authorization must continue enforcing individual user access.

Enable automated database backups, explicitly configure PITR and retention, set deletion protection and maintenance windows, and rehearse a restore. Pick HA versus a single-zone instance based on agreed availability and budget. Define bucket soft-delete/versioning/retention policies and test recovery/deletion behavior for personal data. Proposed operational targets to confirm: routine RPO 24 hours, RTO 4 hours; planned cutover RPO zero through a write freeze and final consistent export. PITR can improve routine RPO, but requires configuration and recovery drills. [Cloud SQL PITR configuration](https://docs.cloud.google.com/sql/docs/postgres/backup-recovery/configure-pitr)

## Environment and secret inventory

| Setting | Destination / requirement |
| --- | --- |
| `APP_ENV` | API: `production` for production; prevent synthetic seeding in every shared environment. |
| `DATABASE_URL` | API secret for runtime DB user; migration job gets a separate credential under the same application setting. Connection syntax depends on selected transport. |
| `POSTGRES_URL`, `POSTGRES_URL_NON_POOLING` | Retire old provider values and fallback precedence after Cloud SQL cutover. |
| `SECRET_KEY` | Secret Manager, unique strong production key at least 32 characters. Decide whether to retain a secure current key temporarily or force all users to reauthenticate. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Review existing 480-minute default; document session behavior. |
| `CORS_ORIGINS` | Exact approved HTTPS frontend origins. |
| `NEXT_PUBLIC_API_URL` | Frontend public build setting: verified Cloud Run HTTPS origin. Also check `dashboard-stream.ts`, which reads it independently. |
| `SEED_DEMO_DATA` / `DEMO_*_PASSWORD` | False / absent in production; remove bootstrap bypass and startup seeding too. Provision first admin separately. |
| `PROFILE_PHOTO_DIR`, `CARBON_DOCUMENT_DIR` | Replace durable local-directory assumptions with proposed bucket/prefix settings; existing settings alone cannot enable GCS. |
| `ASSISTANT_API_KEY`, `ASSISTANT_API_BASE_URL`, `ASSISTANT_MODEL` | Inventory current provider; retire external provider key if moving inference. These legacy provider overrides have since been removed; the implemented assistant uses only `GEMINI_API_KEY` and `CHAT_MODEL`. |
| `GEMINI_API_KEY`, `CHAT_MODEL` | Existing Gemini Developer API option: server-only secret plus a model actually available to the project. Do not assume the default model string works. |
| Proposed GCS / model project settings | Implement and document bucket names, model project/location/model ID, and workload credentials if adopting project-scoped inference. These settings are not implemented yet. |

For consolidated Google Cloud inference, adapt the assistant to the current project-scoped Google model API (Vertex AI documentation now redirects to Gemini Enterprise Agent Platform). Use runtime identity/ADC with refreshable credentials and a verified model/region/quota. The current static API-key client needs more than a base-URL change. Keeping the Gemini Developer API temporarily is a separate, explicitly documented dependency/billing choice. Test the assistant's role filtering, error handling, latency, and data sent to the model. [Google OpenAI-compatible model API](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/migrate/openai/overview)

The current map/geocoding services remain external dependencies even when hosting and storage are fully on GCP. Choose a production tile/imagery/geocoding arrangement. Public Nominatim requires identifying requests, caching, and an aggregate maximum of one request per second; a per-process limiter is insufficient after autoscaling. Do not use it as unrestricted autocomplete. A managed alternative or self-hosting needs its own cost/terms assessment. [Nominatim policy](https://operations.osmfoundation.org/policies/nominatim/)

## Deployment, observability, and cost requirements

Add reviewed infrastructure as code for projects/resources/IAM, with protected remote state if using Terraform. Add App Hosting config, API build/deployment workflow, migration job config, storage implementation/configuration, environment inventory, and a production runbook. Keep application changes and infrastructure changes reviewable independently.

Release sequence: existing CI checks pass → build API image and record immutable digest → deploy/test staging and migration → take production backup → run one migration job → promote compatible API revision → roll out frontend → run acceptance checks. Gate App Hosting production rollouts so GitHub push integration cannot publish ahead of required checks or a compatible backend. Preserve backward compatibility across frontend/API revisions and use expand/contract database changes for rollback.

Retain existing backend/frontend checks, add meaningful regressions for removed bootstrap behavior, private object access, and Cloud SQL connection settings, and run a production-image smoke test against an isolated PostGIS database. These are required implementation checks; no migration implementation or cloud tests have been run as part of this research.

Operational requirements: structured logs without tokens, credentials, farmer details or document bodies; request correlation; uptime checks; alerts on 5xx, latency, DB/storage errors, connection exhaustion, memory/OOM, failed builds/migrations, and model quota errors. Set log retention and an incident owner. Test backup/restore and rollback before launch.

Prepare a regional estimate using actual workload assumptions rather than promising a monthly price:

| Cost component | Inputs to collect |
| --- | --- |
| Cloud SQL | Edition, vCPU/RAM, single-zone or HA, storage growth, backups/PITR, network transfer; include staging. |
| Cloud Run API / frontend | Active hours, minimum instances, concurrency, memory/CPU, requests, open SSE viewers, egress. |
| App Hosting CDN | Cached/uncached GB, cacheability, builds and artifact retention. |
| Cloud Storage | Stored GB, read/write operations, soft-delete/version retention, downloads. |
| Other | Build minutes, logs, secret access, inference tokens, optional load balancer/Cloud Armor/private networking, map provider. |

Cloud SQL is a likely baseline expense for a small deployment because it remains provisioned while web traffic scales down; this is a planning inference, not a measured cost. Use [Cloud SQL pricing](https://cloud.google.com/sql/pricing), [Cloud Run pricing](https://cloud.google.com/run/pricing), and [App Hosting costs](https://firebase.google.com/docs/app-hosting/costs). Configure billing alerts at agreed thresholds and instance limits; alerts-only budgets do not stop spending. Evaluate supported spend caps separately, including their outage behavior. [Billing budgets](https://docs.cloud.google.com/billing/docs/how-to/budgets)

## Execution and cutover checklist

1. **Inventory:** confirm source Vercel team/projects, frontend/API URLs, production commit, root/build commands, all production/preview environment variable names, redirects/headers, domain records, cron jobs, analytics, storage add-ons, integrations and deployment hooks. Confirm actual DB/files/provider access, record counts and sizes, traffic and SSE usage. Export secrets only through controlled secret migration, never into git.
2. **Foundation:** confirm organization/project IDs and billing; create staging/prod separation, IAM, APIs, buckets, Cloud SQL, secrets, Artifact Registry, federation, budgets and monitoring. Agree region, availability, recovery targets and write-outage window.
3. **Application readiness:** complete P0/P1 changes above; prove the Next adapter, Cloud SQL transport, migration job and private storage paths in staging. Provision production admin securely without demo data; load needed species/reference catalogues separately from synthetic farmers/trees.
4. **Rehearsal:** time a protected source DB export/restore and upload copy; verify every table count, UUID/relationship, spatial value/index, role/hash, sequence, Alembic revision and file manifest. Test restoration from backups and record the actual outage estimate.
5. **Prepare cutover:** lower applicable DNS TTL in advance; capture old records, Vercel deployment IDs/configuration, GCP image digests and rollback commands. Attach/verify the domain and stage TLS as far as the Firebase flow permits. Announce maintenance and ensure field users sync queued creates from the old origin before the freeze.
6. **Freeze writes:** block mutations at the old API, not just in the frontend. Account for already open browser sessions, offline queues, uploads and long-lived streams. Stop background writers. Take final consistent DB export and final upload delta; verify both destinations before enabling any new writes.
7. **Promote:** run required schema migrations once, deploy the API with production secrets, build/roll out the frontend against its HTTPS API, switch only required subdomain DNS records, and wait for valid HTTPS. Old frontend/API must stay read-only or direct users to the new site; never let both write independently.
8. **Accept:** verify health/PostGIS, all role logins/permissions, site/tree/batch create/edit, farmer/nursery/harvest/message flows, carbon authorization/measurement/documents, photos, map/geocoding, assistant, live updates across instances, export/report endpoints, direct record refresh, and negative access checks. Confirm no demo data was added and no file references are missing. Record sign-off and monitoring baseline.
9. **Observe and retire:** keep old infrastructure and encrypted backups for an agreed rollback period. After sign-off, remove Vercel domain bindings, hooks, integrations and unused provider resources; revoke old credentials and cancel obsolete billing only after confirming nothing still depends on them.

## Rollback and browser data

Before new production writes, rollback can restore captured DNS and the previous frontend/API deployment against the unchanged source data. After writes begin on GCP, pointing back to an old database loses or splits data. Freeze writes again and reconcile/reverse-migrate GCP changes and uploaded files before any database rollback. Prefer rolling back application revisions while keeping the new DB when schemas are compatible. Database downgrade is not assumed safe.

JWTs and the offline outbox are browser-origin scoped. Inspect and drain queues before moving from a `vercel.app` origin; new hosting cannot read browser storage on that old origin. Preserve existing UUIDs and `client_request_id` values so retries remain idempotent. If the public origin is already `treelife.ejolabs.com`, test same-origin queue replay and auth behavior explicitly; retaining the hostname alone does not solve all outstanding-write races.

## Inputs still needed to finalize provisioning

| Input | Current status |
| --- | --- |
| Existing GCP/Firebase project IDs, organization/folder, billing account and requested account's permissions | Unverified; awaiting account inventory. |
| Vercel frontend/API projects, production URLs, deployment configuration and current commit | User reports Vercel; dashboard details not available locally. |
| Production DB provider/version/size/extensions, source credentials access and backup availability | Neon-related code observed; actual provider unverified. |
| Upload storage location, object count/bytes, recovery/export access | Local filesystem implementation observed; production durability unknown. |
| DNS provider, current subdomain records/TTL/CAA and authorized editor | Unverified. |
| Concurrent users/SSE streams, request volume, file growth, model traffic | Needed for sizing and cost calculation. |
| Allowed data locations, availability target, outage window and recovery policy | Proposed defaults above require a business decision. |
| Assistant provider/model and whether project-scoped Cloud inference is required at cutover | Existing code supports external key-based providers; final selection unverified. |

Migration is complete only when traffic, application data, uploaded bytes, secrets, builds, operations and recovery are on the intended GCP/Firebase setup, with agreed external map/model dependencies recorded and old Vercel/provider resources safely retired.
