# TreeLife custom domain cutover

Public URL: https://treelife.ejolabs.com

Firebase backend: `treelife-web`, project `treelife-516811`, region `europe-west4`.
DNS provider: Squarespace (confirmed by the domain owner).

## Current state (12 December 2026)

The Firebase custom-domain form was submitted for `treelife.ejolabs.com`.
Firebase displayed “preparing setup instructions”; registration completion and
the required record values have not been verified. No DNS records were changed.
The existing generated frontend remains the previously verified address:
https://treelife-web--treelife-516811.europe-west4.hosted.app

## Activate the domain

1. Open Firebase → App Hosting → `treelife-web` → Settings → Domains.
   Resume setup for `treelife.ejolabs.com`; check the existing domain list before
   attempting to add it again. Capture the exact records Firebase supplies.
2. In Squarespace, open `ejolabs.com` → DNS settings. Save the existing records
   and TTLs before editing. Add only Firebase's required records. In a relative
   Host field, `treelife.ejolabs.com` becomes `treelife`, and a verification name
   ending in `.ejolabs.com` loses that suffix. Confirm the full resulting name
   before saving; do not append `ejolabs.com` twice.
3. Use only the routing and ownership values from this backend's Firebase setup.
   Do not assume a CNAME to the generated application URL is sufficient. Remove
   conflicting records only where Firebase explicitly requires it for this
   hostname. Preserve apex, `www`, mail, and unrelated verification records.
   Check existing CAA restrictions if certificate issuance fails.
4. Return to Firebase and verify the records. Wait for Connected status and a
   valid HTTPS certificate. Keep any certificate-validation records in DNS so
   renewal continues to work.
5. Verify the following with certificate validation enabled:

   | URL | Expected result |
   | --- | --- |
   | `https://treelife.ejolabs.com/` | HTTP 200 |
   | `https://treelife.ejolabs.com/login` | HTTP 200 |
   | `https://treelife.ejolabs.com/api/v1/health` | HTTP 200, healthy database/PostGIS |
   | `https://treelife.ejolabs.com/api/v1/trees` without login | HTTP 401 |
   | Direct Cloud Run API without Google identity | HTTP 403 |

6. With an intended account, verify login, uploads, downloads, maps, and live
   streams. Login and queued offline writes are browser-origin scoped: users
   must finish pending writes on the old origin and log in on the new domain.
   Retain the generated URL during the transition; do not force redirects yet.
7. Once these checks pass, deploy the prepared workflow URL change and update
   STATUS.md with observed results and the exact records applied. Any TreeLife
   link on the Ejo Labs website should then point to the public URL above.

Browser API calls already use same-origin `/api/v1` through the Next.js proxy.
Keep `NEXT_PUBLIC_API_URL=/` and the private `BACKEND_API_URL` as configured.
The backend deployment already allows `https://treelife.ejolabs.com` in CORS.
No additional API domain, public Cloud Run access, or authentication change is
needed to attach this frontend domain.

If the custom hostname fails, keep users on the generated URL while correcting
DNS. Restore only this change's DNS records from the saved snapshot if needed.

Reference: [Firebase App Hosting custom domains](https://firebase.google.com/docs/app-hosting/custom-domain).
