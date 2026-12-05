// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";
import { GET, POST } from "./route";

vi.mock("google-auth-library", () => ({
  GoogleAuth: class {
    async getIdTokenClient() {
      return { getRequestHeaders: async () => new Headers({ authorization: "Bearer google-private-token" }) };
    }
  },
}));

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});
const context = { params: Promise.resolve({ path: ["trees"] }) };

describe("private backend proxy", () => {
  it("keeps Google identity separate from TreeLife login and streams the response", async () => {
    vi.stubEnv("BACKEND_API_URL", "https://backend.run.app");
    const fetcher = vi.fn().mockResolvedValue(new Response("event: trees\ndata: {}\n\n", {
      headers: { "content-type": "text/event-stream", authorization: "must-not-leak" },
    }));
    vi.stubGlobal("fetch", fetcher);
    const response = await GET(new Request("https://frontend.hosted.app/api/v1/trees?district=Kigali", {
      headers: { authorization: "Bearer treelife-user-token", "x-serverless-authorization": "attacker" },
    }), context);
    const [url, options] = fetcher.mock.calls[0];
    expect(url.toString()).toBe("https://backend.run.app/api/v1/trees?district=Kigali");
    expect(options.headers.get("authorization")).toBe("Bearer treelife-user-token");
    expect(options.headers.get("x-serverless-authorization")).toBe("Bearer google-private-token");
    expect(options.redirect).toBe("manual");
    expect(response.headers.has("authorization")).toBe(false);
    expect(response.headers.get("cache-control")).toContain("private, no-store");
    expect(await response.text()).toContain("event: trees");
  });

  it("preserves upload bytes and backend authorization failures", async () => {
    vi.stubEnv("BACKEND_API_URL", "https://backend.run.app");
    const fetcher = vi.fn().mockResolvedValue(new Response('{"detail":"forbidden"}', { status: 403 }));
    vi.stubGlobal("fetch", fetcher);
    const request = new Request("https://frontend.hosted.app/api/v1/trees", { method: "POST", body: "upload-data" });
    const response = await POST(request, context);
    expect(fetcher.mock.calls[0][1].body).toBe(request.body);
    expect(response.status).toBe(403);
  });

  it("fails closed when the backend is missing or malformed", async () => {
    vi.stubEnv("BACKEND_API_URL", "");
    expect((await GET(new Request("https://frontend.hosted.app/api/v1/trees"), context)).status).toBe(503);
    vi.stubEnv("BACKEND_API_URL", "http://backend.run.app");
    expect((await GET(new Request("https://frontend.hosted.app/api/v1/trees"), context)).status).toBe(502);
  });
});
