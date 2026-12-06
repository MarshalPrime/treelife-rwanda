// @vitest-environment node
import { afterEach, expect, it, vi } from "vitest";

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.resetModules();
});

it.each([
  ["/", "/api/v1/health"],
  ["https://api.example.com/", "https://api.example.com/api/v1/health"],
])("routes browser API requests with base %s", async (base, expectedUrl) => {
  vi.resetModules();
  vi.stubEnv("NEXT_PUBLIC_API_URL", base);
  const fetcher = vi.fn().mockResolvedValue(Response.json({ status: "ok" }));
  vi.stubGlobal("fetch", fetcher);
  const { api } = await import("./api");
  expect(await api("/health")).toEqual({ status: "ok" });
  expect(fetcher.mock.calls[0][0]).toBe(expectedUrl);
});
