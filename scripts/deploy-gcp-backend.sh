#!/usr/bin/env bash
# Run from the repository root, locally with gcloud or in Google Cloud Shell.
set -euo pipefail
: "${GCP_PROJECT_ID:=treelife-516811}"
: "${GCP_REGION:=europe-west4}"
: "${CLOUD_SQL_INSTANCE:?Set CLOUD_SQL_INSTANCE to project:region:instance}"
: "${UPLOAD_BUCKET:?Set UPLOAD_BUCKET to the private uploads bucket name}"
: "${UPLOAD_PREFIX:?Set UPLOAD_PREFIX to the designated upload prefix}"
: "${DATABASE_SECRET_VERSION:?Set DATABASE_SECRET_VERSION to a numeric version}"
: "${MIGRATION_SECRET_VERSION:?Set MIGRATION_SECRET_VERSION to a numeric version}"
: "${JWT_SECRET_VERSION:?Set JWT_SECRET_VERSION to a numeric version}"
: "${CORS_ORIGINS:?Set CORS_ORIGINS to allowed frontend origins}"
: "${ACCESS_TOKEN_EXPIRE_MINUTES:?Set ACCESS_TOKEN_EXPIRE_MINUTES}"
for version in "$DATABASE_SECRET_VERSION" "$MIGRATION_SECRET_VERSION" "$JWT_SECRET_VERSION"; do
  [[ "$version" =~ ^[0-9]+$ ]] || { echo 'Secret versions must be numeric.' >&2; exit 1; }
done
command -v gcloud >/dev/null
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"
API_ACCOUNT="treelife-api@${GCP_PROJECT_ID}.iam.gserviceaccount.com"
MIGRATION_ACCOUNT="treelife-migrate@${GCP_PROJECT_ID}.iam.gserviceaccount.com"

build_image() {
RELEASE_ID="$(git rev-parse --short=12 HEAD)-$(date -u +%Y%m%d%H%M%S)"
IMAGE="${GCP_REGION}-docker.pkg.dev/${GCP_PROJECT_ID}/treelife/api:${RELEASE_ID}"
gcloud builds submit backend --project="$GCP_PROJECT_ID" --tag="$IMAGE" \
  --service-account="projects/${GCP_PROJECT_ID}/serviceAccounts/treelife-build@${GCP_PROJECT_ID}.iam.gserviceaccount.com" \
  --gcs-log-dir="gs://${GCP_PROJECT_ID}_cloudbuild/logs" --quiet
# Capture the digest so the job and service execute exactly the same image.
DIGEST="$(gcloud artifacts docker images describe "$IMAGE" --project="$GCP_PROJECT_ID" --format='value(image_summary.digest)')"
[[ "$DIGEST" == sha256:* ]] || { echo 'Image digest unavailable.' >&2; exit 1; }
PINNED_IMAGE="${IMAGE%:*}@${DIGEST}"
if [[ -n "${GITHUB_OUTPUT:-}" ]]; then printf 'image=%s\n' "$PINNED_IMAGE" >> "$GITHUB_OUTPUT"; fi

}

run_migrations() {
gcloud run jobs deploy treelife-migrate --project="$GCP_PROJECT_ID" --region="$GCP_REGION" \
  --image="$PINNED_IMAGE" --service-account="$MIGRATION_ACCOUNT" \
  --set-cloudsql-instances="$CLOUD_SQL_INSTANCE" --command=python --args=-m,app.db.release \
  --set-env-vars=APP_ENV=production,SEED_DEMO_DATA=false \
  --set-secrets="DATABASE_URL=treelife-migration-database-url:${MIGRATION_SECRET_VERSION}" \
  --tasks=1 --parallelism=1 --max-retries=0 --task-timeout=600s --quiet
if [[ -n "${ADMIN_EMAIL:-}" ]]; then
  EXEC_ENV="^|^ADMIN_EMAIL=${ADMIN_EMAIL}"
  if [[ -n "${ADMIN_FULL_NAME:-}" ]]; then
    EXEC_ENV+="|ADMIN_FULL_NAME=${ADMIN_FULL_NAME}"
  fi
  if [[ -n "${ADMIN_PASSWORD_HASH:-}" ]]; then
    EXEC_ENV+="|ADMIN_PASSWORD_HASH=${ADMIN_PASSWORD_HASH}"
  fi
  gcloud run jobs execute treelife-migrate --project="$GCP_PROJECT_ID" --region="$GCP_REGION" \
    --update-env-vars="$EXEC_ENV" --wait --quiet
else
  gcloud run jobs execute treelife-migrate --project="$GCP_PROJECT_ID" --region="$GCP_REGION" --wait --quiet
fi

}

deploy_api() {
# A migration failure exits above; the existing API revision remains unchanged.
API_SECRETS="DATABASE_URL=treelife-database-url:${DATABASE_SECRET_VERSION},SECRET_KEY=treelife-jwt-key:${JWT_SECRET_VERSION}"
API_SECRETS+=",GEMINI_API_KEY=treelife-gemini-key:latest"
# Custom separator permits multiple comma-separated CORS origins.
API_ENV="^|^APP_ENV=production|SEED_DEMO_DATA=false|CORS_ORIGINS=${CORS_ORIGINS}|ACCESS_TOKEN_EXPIRE_MINUTES=${ACCESS_TOKEN_EXPIRE_MINUTES}|GCP_PROJECT_ID=${GCP_PROJECT_ID}|UPLOAD_BUCKET=${UPLOAD_BUCKET}|UPLOAD_PREFIX=${UPLOAD_PREFIX}"
gcloud run deploy treelife-api --project="$GCP_PROJECT_ID" --region="$GCP_REGION" \
  --image="$PINNED_IMAGE" --service-account="$API_ACCOUNT" \
  --execution-environment=gen2 --port=8000 --cpu=1 --memory=1Gi \
  --concurrency=20 --min-instances=0 --max-instances=3 --timeout=900s \
  --set-cloudsql-instances="$CLOUD_SQL_INSTANCE" \
  --set-env-vars="$API_ENV" --set-secrets="$API_SECRETS" \
  --remove-volume=uploads --remove-volume-mount=/mnt/uploads \
  --startup-probe=httpGet.path=/healthz,httpGet.port=8000 \
  --liveness-probe=httpGet.path=/healthz,httpGet.port=8000 \
  --quiet
API_URL="$(gcloud run services describe treelife-api --project="$GCP_PROJECT_ID" --region="$GCP_REGION" --format='value(status.url)')"
printf 'API deployed: %s\nKeep Firebase NEXT_PUBLIC_API_URL=/ to use its authenticated server proxy.\n' "$API_URL"
if [[ -n "${GITHUB_OUTPUT:-}" ]]; then printf 'url=%s\n' "$API_URL" >> "$GITHUB_OUTPUT"; fi

}

case "${1:-all}" in
  build) build_image ;;
  migrate) : "${PINNED_IMAGE:?Set PINNED_IMAGE to the built digest}"; run_migrations ;;
  deploy) : "${PINNED_IMAGE:?Set PINNED_IMAGE to the built digest}"; deploy_api ;;
  all) build_image; run_migrations; deploy_api ;;
  *) echo "Usage: $0 [all|build|migrate|deploy]" >&2; exit 2 ;;
esac
