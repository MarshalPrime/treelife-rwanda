# Initial GCP deployment status

Project: `treelife-516811` (number `209055996793`).
Region: `europe-west4`. Administrator: `bosco.kalinijabo@ejolabs.com`.

## Deployed

- API: `https://treelife-api-209055996793.europe-west4.run.app`
- Initial manual revision: `treelife-api-00001-558`
- Initial manual image: `europe-west4-docker.pkg.dev/treelife-516811/treelife/api@sha256:35adf587d50d4e30641de0b11c58a80f4047eadb0afb14ad4e8e9cd0de7a51f9`
- Build: `4b4e5482-7620-4c24-b25f-0cc7cdcd06a3`
- Private uploads bucket: `gs://treelife-516811-uploads`; mounted at `/mnt/uploads`
- Cloud SQL: `treelife-db`, PostgreSQL 16, Enterprise, db-f1-micro, single-zone,
  10 GB SSD, automated backups/PITR and deletion protection enabled.
- Connection: `treelife-516811:europe-west4:treelife-db`; database `treelife`
- PostGIS installed; Alembic job succeeded: `treelife-migrate-5wpth`.
- No application/demo data imported or seeded.

## Credentials and identities

New generated values are in Secret Manager, all at numeric version `1`:

| Secret | Access |
| --- | --- |
| `treelife-database-url` | API service account; restricted SQL runtime user |
| `treelife-migration-database-url` | Migration service account; schema-creating SQL user |
| `treelife-jwt-key` | API service account |
| `treelife-admin-database-url` | Administrative access only; never granted to migration/API accounts |

Runtime: `treelife-api@treelife-516811.iam.gserviceaccount.com`.
Migration: `treelife-migrate@treelife-516811.iam.gserviceaccount.com`.
Build: `treelife-build@treelife-516811.iam.gserviceaccount.com`.

Runtime/migration identities have Cloud SQL Client. Runtime has object access only
to the uploads bucket. Build identity has image push access on the repository and
source/log access on the build bucket. Database users were provisioned through the
signed-in administrator and Cloud SQL Auth Proxy; no service account received the
administrator secret. Existing Vercel secrets were not accessed.

## Verification

Authenticated calls to `/api/v1/health` returned 200 with database `ok` and PostGIS
3.6. A call to `/api/v1/trees` without a TreeLife JWT returned 401. CORS allows
`https://treelife.ejolabs.com`. Cloud Run internal `/healthz` probes pass; a public
request to that reserved path can return a Google frontend 404, so use
`/api/v1/health` for external readiness checks.

The runtime role has no superuser, database-creation or role-creation privileges,
and cannot create objects in the public schema. Alembic revision is
`0023_harvest_interests`; users and trees each have zero rows. The private storage
mount passed a write/read/delete check in execution `treelife-image-check-v4htp`.

## Pending decisions and remaining work

- Public invocation: the organization rejects an IAM `allUsers` binding. The API
  currently requires Google IAM invocation and cannot yet be called directly by
  ordinary browsers. Explicit approval requested before disabling the Cloud Run
  invoker IAM check; TreeLife JWT/role checks would remain enabled.
- Optional Gemini: APIs enabled, but key creation was rejected by automatic review
  as an optional persistent credential/potential model cost. Explicit approval
  requested. No key created; assistant currently unconfigured.
- GitHub federation is configured for the exact repository/main workflow through
  `treelife-deploy`. Nonsecret settings are in the workflow; no manual GitHub
  variable entry is required. Repository publication and first pipeline validation
  are in progress. Vercel automatic Git deployments are disabled in repository config.
- Frontend GitHub rollout: set `NEXT_PUBLIC_API_URL` to the API origin above for
  BUILD and RUNTIME, add the actual Firebase origin to API CORS, and resolve the
  public-invocation decision before frontend acceptance.
- Manual data/files import, first administrator provisioning, domain cutover and
  final application acceptance remain pending. Existing Vercel/DNS unchanged.

Cloud SQL is billable while provisioned. The small single-zone instance is an
initial pilot configuration, not an HA production availability commitment.

## Firebase frontend workflow preparation

App Hosting target `treelife-web` is created in `europe-west4` without a native
GitHub connection. URL: `https://treelife-web--treelife-516811.europe-west4.hosted.app`.
The GitHub workflow now includes frontend source deployment and verification;
first rollout verification is in progress. The server proxy authenticates to the
private backend with the frontend compute identity, so public API invocation is
not required for this frontend. Database values and Google identity tokens remain
on the server. DNS and data imports remain manual.

## Approved Firebase rollout access

On 6 December 2026, the user explicitly approved granting `treelife-deploy` the
project-scoped custom role `treelifeFrontendRollouts` in `treelife-516811`. It has
only build creation, rollout creation, and traffic update permissions for App
Hosting. The backend-name-scoped IAM condition did not permit build creation.
The role is now applied and release run `47679341305` has been retried.

The quota-project override was removed from the GitHub workflow because it
interfered with federation before service-account impersonation. The corrected
backend build, migration, rollout, and authenticated health checks succeeded.
Software commit for the frontend rollout is `62e37d0283ae2e6fa69c87fe174a9856c8451c44`.
