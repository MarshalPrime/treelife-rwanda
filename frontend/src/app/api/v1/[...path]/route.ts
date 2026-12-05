import { GoogleAuth } from "google-auth-library";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const auth = new GoogleAuth();
type Context = { params: Promise<{ path: string[] }> };

// Keep Google credentials on the server. TreeLife's bearer token stays separate.
async function proxy(request: Request, context: Context): Promise<Response> {
  const origin = process.env.BACKEND_API_URL;
  if (!origin) {
    return Response.json({ detail: "The backend connection is not configured." }, { status: 503 });
  }
  try {
    const backend = new URL(origin);
    if (backend.protocol !== "https:" || backend.pathname !== "/" || backend.search || backend.hash) {
      throw new Error("BACKEND_API_URL must be an HTTPS origin");
    }
    const { path } = await context.params;
    if (path.some((part) => part === "." || part === "..")) {
      return Response.json({ detail: "Invalid API path." }, { status: 400 });
    }
    const target = new URL(`/api/v1/${path.map(encodeURIComponent).join("/")}`, backend.origin);
    target.search = new URL(request.url).search;
    const client = await auth.getIdTokenClient(backend.origin);
    const identity = await client.getRequestHeaders();
    const identityToken = identity.get("authorization");
    if (!identityToken) throw new Error("Google identity token unavailable");
    const headers = new Headers({ "X-Serverless-Authorization": identityToken });
    for (const name of ["authorization", "accept", "content-type", "range", "if-none-match", "if-modified-since"]) {
      const value = request.headers.get(name);
      if (value) headers.set(name, value);
    }
    const init: RequestInit & { duplex?: "half" } = {
      method: request.method,
      headers,
      cache: "no-store",
      redirect: "manual",
      signal: request.signal,
    };
    if (request.method !== "GET" && request.method !== "HEAD" && request.body) {
      init.body = request.body;
      init.duplex = "half";
    }
    const upstream = await fetch(target, init);
    const responseHeaders = new Headers();
    for (const name of ["content-type", "content-disposition", "cache-control", "etag", "last-modified", "content-range", "accept-ranges"]) {
      const value = upstream.headers.get(name);
      if (value) responseHeaders.set(name, value);
    }
    responseHeaders.set("cache-control", "private, no-store, no-transform");
    // Stream files and SSE directly; never expose or forward the Google token.
    return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
  } catch {
    return Response.json({ detail: "The backend could not be reached. Please try again." }, { status: 502 });
  }
}

export { proxy as GET, proxy as POST, proxy as PUT, proxy as PATCH, proxy as DELETE, proxy as OPTIONS, proxy as HEAD };
