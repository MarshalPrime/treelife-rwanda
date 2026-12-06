// A root-relative base keeps Firebase browser requests on the authenticated proxy.
// Trim the final slash so '/' and absolute origins both compose with '/api/v1'.
export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
