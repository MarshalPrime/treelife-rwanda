// @vitest-environment node
import { afterEach, expect, it, vi } from "vitest";
import { PHASE_DEVELOPMENT_SERVER, PHASE_PRODUCTION_BUILD } from "next/constants.js";

const file = vi.hoisted(() => ({
  exists: true,
  content: "NEXT_PUBLIC_API_URL=http://127.0.0.1:18765\n",
}));
vi.mock("node:fs", () => ({
  existsSync: () => file.exists,
  readFileSync: () => file.content,
}));
afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
  file.exists = true;
  file.content = "NEXT_PUBLIC_API_URL=http://127.0.0.1:18765\n";
});
async function config(phase) {
  const { default: createConfig } = await import(/* @vite-ignore */ "../../next.config.mjs");
  return createConfig(phase);
}

it("uses NEXT_PUBLIC_API_URL from the root .env in development", async () => {
  expect((await config(PHASE_DEVELOPMENT_SERVER)).env.NEXT_PUBLIC_API_URL)
    .toBe("http://127.0.0.1:18765");
});

it("ignores stale exported API routing when the local root .env is present", async () => {
  vi.stubEnv("NEXT_PUBLIC_API_URL", "http://127.0.0.1:8000");
  expect((await config(PHASE_DEVELOPMENT_SERVER)).env.NEXT_PUBLIC_API_URL)
    .toBe("http://127.0.0.1:18765");
});

it("preserves production routing supplied by the deployment environment", async () => {
  vi.stubEnv("NEXT_PUBLIC_API_URL", "/");
  expect((await config(PHASE_PRODUCTION_BUILD)).env.NEXT_PUBLIC_API_URL).toBe("/");
});

it("accepts environment routing when there is no local root .env", async () => {
  file.exists = false;
  vi.stubEnv("NEXT_PUBLIC_API_URL", "https://api.example.com");
  expect((await config(PHASE_DEVELOPMENT_SERVER)).env.NEXT_PUBLIC_API_URL)
    .toBe("https://api.example.com");
});

it("fails clearly when local API configuration is missing", async () => {
  file.content = "";
  vi.stubEnv("NEXT_PUBLIC_API_URL", undefined);
  await expect(config(PHASE_DEVELOPMENT_SERVER)).rejects.toThrow("Set NEXT_PUBLIC_API_URL");
});

it.each([
  "NEXT_PUBLIC_API_URL:?Set NEXT_PUBLIC_API_URL in .env",
  "https://api.example.com/api/v1",
  "https://api.example.com?key=private",
  "https://user:private@api.example.com",
  "//api.example.com",
])("rejects malformed or unsafe API routing at build time: %s", async (value) => {
  vi.stubEnv("NEXT_PUBLIC_API_URL", value);
  await expect(config(PHASE_PRODUCTION_BUILD)).rejects.toThrow("must be an HTTP(S) origin or /");
});
