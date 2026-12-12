# Deployment status

Verified on 6 December 2026.

- Live frontend: https://treelife-web--treelife-516811.europe-west4.hosted.app
- Private API: https://treelife-api-209055996793.europe-west4.run.app
- Successful release: https://github.com/MarshalPrime/treelife-rwanda/actions/runs/47682197862
- Tested software commit: `a5f61379ccf2898f137f16ced13d251dffc1c76b`

GitHub runs CI, builds and deploys the backend, applies database migrations in a
separate job, deploys frontend source through Firebase CLI, and verifies the
frontend/private API connection. No native Firebase GitHub repository connection
is required.

## Verified behavior

- Homepage and login page: HTTP 200.
- Frontend `/api/v1/health`: HTTP 200; database and PostGIS healthy.
- Frontend `/api/v1/trees` without TreeLife login: HTTP 401.
- Direct backend health without Google identity: HTTP 403 (API remains private).
- Backend and frontend GitHub CI passed, including proxy and routing tests.

Browser API requests stay on the frontend origin. The server proxy authenticates
to the backend using Google identity and forwards TreeLife's bearer token
separately. Google identity tokens remain server-side. Proxy responses disable
caching.

## Remaining work

- Complete `treelife.ejolabs.com` setup using [the cutover checklist](CUSTOM-DOMAIN.md).
  On 12 December 2026 the Firebase Add custom domain form was submitted and
  displayed “preparing setup instructions.” Registration completion, DNS records,
  and TLS have not yet been verified. DNS is managed in Squarespace; no DNS
  changes were made in this session. The prepared GitHub workflow now targets
  the custom URL; activate and verify the domain before deploying that change.
- Import the intended data/files and provision the intended user/admin accounts.
  The agent did not seed demo data; manual imports have not been verified.
- Configure the optional assistant separately with an approved provider key/model.
- Complete application acceptance with the intended accounts and data, including
  uploads, maps, carbon workflows, live streams and recovery drills.
