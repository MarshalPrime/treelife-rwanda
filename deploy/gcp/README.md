# Deploy TreeLife to treelife-516811

Repository preparation is implemented. Initial cloud provisioning has started;
see [live deployment status](STATUS.md). GitHub settings and manual data imports
remain separate steps.
Use `europe-west4` throughout. Run the commands from an authenticated Cloud Shell
checkout of this repository, or a terminal with Google Cloud CLI installed.

## 1. Provision the foundation

```bash
gcloud config set project treelife-516811
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com sqladmin.googleapis.com secretmanager.googleapis.com storage.googleapis.com iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com
gcloud artifacts repositories create treelife --repository-format=docker --location=europe-west4
gcloud iam service-accounts create treelife-api
gcloud iam service-accounts create treelife-migrate
gcloud storage buckets create gs://treelife-516811-uploads --location=europe-west4 --uniform-bucket-level-access --public-access-prevention
```

These are one-time creation commands. If a resource already exists, inspect and
reuse it rather than deleting it. Create a Cloud SQL PostgreSQL instance in
`europe-west4` after reviewing the displayed cost. Match its major version to the
source data (local development uses PostgreSQL 16). Enable backups, PITR and
deletion protection. Record its instance connection name. The deployment uses
Cloud Run's managed Cloud SQL socket integration, without authorized public
PostgreSQL networks. Private-only instances need separately configured VPC egress.

Create database `treelife`, a schema-owner/migration SQL user and a separate runtime
SQL user. Install PostGIS using an authorized DB administrator. The migration user
owns application objects; grant the runtime user CONNECT, schema USAGE, table
SELECT/INSERT/UPDATE/DELETE and sequence USAGE/SELECT, including default privileges
for future objects created by the migration user. Runtime must not own the schema.

Grant Cloud SQL Client to both service accounts. Grant Storage Object User on the
uploads bucket only to `treelife-api`. Enable uniform access/public access prevention;
do not make uploaded documents public.

## 2. Add secrets manually

Create these Secret Manager secrets. Database and JWT bindings use their recorded numeric versions; Gemini uses `latest`:

| Secret name | Value |
| --- | --- |
| `treelife-database-url` | Runtime user SQLAlchemy URL |
| `treelife-migration-database-url` | Migration user SQLAlchemy URL |
| `treelife-jwt-key` | Strong signing key, at least 32 characters |
| `treelife-gemini-key` | Gemini Developer API key, bound as `GEMINI_API_KEY` |

Socket URL shape (URL-encode special characters in username/password):

```text
postgresql+psycopg://USER:PASSWORD@/treelife?host=/cloudsql/treelife-516811:europe-west4:INSTANCE
```

Grant Secret Accessor on the runtime DB/JWT/Gemini secrets to the API
service account; grant access to only the migration DB secret to the migration
service account. Do not copy secret values into GitHub variables or source files.

## 3. First backend deployment

From the repository root, set nonsecret parameters:

```bash
export CLOUD_SQL_INSTANCE=treelife-516811:europe-west4:YOUR_INSTANCE
export UPLOAD_BUCKET=treelife-516811-uploads
export UPLOAD_PREFIX=tree-uploads
export DATABASE_SECRET_VERSION=1
export MIGRATION_SECRET_VERSION=1
export JWT_SECRET_VERSION=1
export CORS_ORIGINS=https://treelife.ejolabs.com
export ACCESS_TOKEN_EXPIRE_MINUTES=480
bash scripts/deploy-gcp-backend.sh
```

Gemini is bound directly to `treelife-gemini-key:latest`. Its model defaults to
`chat_model` in `backend/app/core/config.py`; no Gemini-specific GitHub variables
or version parameters are needed. Cloud Run resolves the key when an instance
starts; deploy a new revision after key rotation to update all instances.

Replace versions with the actual versions created. The deploying identity needs
Cloud Build submission/read permissions, permission to use the configured build
identity, Cloud Run service/job administration and job execution, Artifact Registry
read access, and Service Account User on the runtime/migration identities. The
script uses the dedicated `treelife-build` account, which needs Artifact Registry
Writer on the repository and Storage Object User plus Storage Legacy Bucket Reader
on the project build-source/log bucket. The caller also needs permission to use
this build identity.

The script builds one image, resolves its digest, runs a serialized Alembic job
with no retries, then deploys that digest to the API and leaves database/PostGIS health verification to the workflow. It preserves the existing invocation policy; browser access is a separate decision.
Migrations must remain compatible with the currently running API. Back up before
upgrades. A failed migration prevents API promotion, but does not automatically
undo earlier SQL statements or reverse schema changes.

Uploads use the Cloud Storage Python client directly, with `GCP_PROJECT_ID`, `UPLOAD_BUCKET`
and `UPLOAD_PREFIX=tree-uploads` supplied by the deployment script. New files go
under `tree-uploads/`, which appears automatically on the first upload. No filesystem mount or
static service-account key is needed. The API runtime identity needs bucket-scoped
`roles/storage.objectUser`; keep uniform bucket-level access and public access
prevention enabled. The backend checks application permissions before returning
bytes through the existing authenticated endpoints.

Migration `0024_upload_object_keys` adds nullable object keys. Existing objects
remain readable at `profiles/USER_ID.EXT`, `carbon/DOCUMENT_ID.EXT` and
`carbon/measurement-MEASUREMENT_ID.EXT` in the same bucket. New replacement photos
use unique keys; the database reference commits before the old object is deleted.
Failed database commits attempt to remove the new object. Failed cleanup is
logged and may leave an unreferenced private object requiring manual cleanup.
Cloud Storage and PostgreSQL do not share a transaction.

If migrating files from another location, copy them under those same prefixes
and verify authenticated downloads before switching storage configuration. A
change of bucket alone does not move bytes. Existing uploads in the configured
production bucket need no copying. Run the normal migration-before-deployment
workflow. Avoid rolling back to older application code after new keyed uploads
have been created; old code cannot resolve their keys.

## 4. GitHub backend deployments

The GCP connection is configured with Workload Identity Federation:

- Pool/provider: `projects/209055996793/locations/global/workloadIdentityPools/treelife-github/providers/github`
- Deployment identity: `treelife-deploy@treelife-516811.iam.gserviceaccount.com`
- Trust is restricted to immutable repository ID `1433745152`, owner ID `96352829`,
  branch `main`, and `.github/workflows/deploy-gcp.yml` on that branch.
- Cloud Run modification rights apply only to `treelife-api` and `treelife-migrate`.
  The identity can submit builds and use the three dedicated runtime/build accounts.
  It has no project-wide Cloud Run administration grant and no downloaded key.

Nonsecret project/resource names and secret version numbers are checked into
`.github/workflows/deploy-gcp.yml`. Secret values remain solely in Secret Manager;
no GitHub environment variables or secrets need to be entered for the initial
backend workflow. The `production` environment can be given approval rules later
by a repository administrator.

Pushes to main run CI. A successful CI run from a main-branch push triggers separate
build, migration, API deployment, and authenticated database/PostGIS health-check
steps in **Deploy TreeLife to GCP**. GitHub Actions also offers a manual retry on
main. Every run records the tested commit, immutable image digest and API URL in
its job summary. Build and migration logs include links to their GCP executions.

`git.deploymentEnabled=false` in root/frontend/backend `vercel.json` disables
Vercel automatic Git deployments for those project roots, without deleting the
existing deployed site or changing DNS. If a Vercel project uses a custom config
path, its dashboard setting must be checked separately.

Deployment deliberately preserves Cloud Run's existing invocation policy. It does
not change organization policy or disable the Google invoker IAM check. The health
check authenticates through the GitHub identity, so it works while browser access
is awaiting the separate public-access decision.

## 5. Firebase frontend from GitHub Actions

App Hosting target `treelife-web` is created in `europe-west4` without a native
GitHub repository link. The existing GCP workflow deploys source with pinned
Firebase CLI `15.38.1` after CI, backend rollout and authenticated backend health
checks. `firebase.json` selects app root `frontend`, always deploys from source,
and excludes backend files, local environment files and temporary credentials.

Public frontend URL: `https://treelife.ejolabs.com` (DNS/TLS activation pending;
see [domain cutover](CUSTOM-DOMAIN.md)). The generated Firebase URL remains
`https://treelife-web--treelife-516811.europe-west4.hosted.app` for diagnostics.

`frontend/apphosting.yaml` sets:

- `NEXT_PUBLIC_API_URL` to `/` at build/runtime, so browser API calls
  stay on the frontend origin.
- `BACKEND_API_URL` to `https://treelife-api-209055996793.europe-west4.run.app`,
  available only to server runtime code.

The Next.js `/api/v1/[...path]` route obtains a Google ID token from its runtime
identity and calls the private API with `X-Serverless-Authorization`. It forwards
TreeLife's bearer token separately, and streams file/SSE responses. Tokens are not
returned to the browser. The frontend compute identity has Cloud Run Invoker only
on the TreeLife API. TreeLife's normal login and role checks still apply.

This setup works with the existing Cloud Run invocation policy. It does not need
public API access or a browser CORS exception for Firebase's generated domain.
Do not override `NEXT_PUBLIC_API_URL` in the Firebase console with the direct API
origin: doing so bypasses the proxy and results in Google IAM 403 responses.

The deployment identity has App Hosting Viewer plus the explicitly approved
project-scoped `treelifeFrontendRollouts` custom role. Its only write permissions
are `firebaseapphosting.builds.create`, `firebaseapphosting.rollouts.create`, and
`firebaseapphosting.traffic.update`. These apply to all App Hosting targets in this
project; currently only `treelife-web` exists. A backend-name condition was tested
and denied build creation. GitHub federation remains restricted to this repository
and main deployment workflow. Source upload access is limited to the private
Firebase source bucket. No static Google key or Firebase CI token is stored in GitHub.

Verify the frontend home page, `/api/v1/health`, and a 401 response from
`/api/v1/trees` without a TreeLife login. Full end-user testing requires your
manual database import or intentionally provisioned users.

Complete the [domain cutover](CUSTOM-DOMAIN.md) before deploying the workflow
change that verifies `treelife.ejolabs.com`. DNS has not been changed by this workflow.

## 6. Data and acceptance

Import the database manually with a tested schema/data strategy: do not restore a
full schema on top of tables already created by Alembic. Restore into an empty
isolated DB, verify its Alembic revision, then apply remaining migrations, or use a
carefully matched data-only import. Keep UUIDs, relationships, password hashes,
client_request_id values and file/object names intact. Demo seed is never automatic
and now refuses APP_ENV=production, even if SEED_DEMO_DATA is true. Import demo data
manually if desired; no synthetic or default-admin accounts are created on startup.

Verify `/healthz`, `/api/v1/health`, each role's access, create/edit, uploads and
cross-instance reads, dashboard SSE/reconnection, maps and assistant. Verify
forbidden file access and restarting/scaling the API. Review logs and billing.
Full data/rollback checklist: [migration plan](../../docs/gcp-migration-plan.md).

Official references:

- [Cloud Storage mounts](https://docs.cloud.google.com/run/docs/configuring/services/cloud-storage-volume-mounts)
- [Cloud Run migration jobs](https://docs.cloud.google.com/run/docs/create-jobs)
- [GitHub federation](https://docs.cloud.google.com/iam/docs/workload-identity-federation-with-deployment-pipelines)
- [App Hosting configuration](https://firebase.google.com/docs/app-hosting/configure)
