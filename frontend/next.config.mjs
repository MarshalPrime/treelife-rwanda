import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { parseEnv } from "node:util";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants.js";

const sharedPath = fileURLToPath(new URL("../.env", import.meta.url));

export default function createConfig(phase) {
  const shared = existsSync(sharedPath) ? parseEnv(readFileSync(sharedPath, "utf8")) : {};
  const apiUrl = phase === PHASE_DEVELOPMENT_SERVER
    ? shared.NEXT_PUBLIC_API_URL ?? process.env.NEXT_PUBLIC_API_URL
    : process.env.NEXT_PUBLIC_API_URL ?? shared.NEXT_PUBLIC_API_URL;
  if (!apiUrl?.trim()) throw new Error("Set NEXT_PUBLIC_API_URL in .env or the build environment.");

  const value = apiUrl.trim();
  if (value !== "/") {
    let url;
    try { url = new URL(value); } catch { /* Report the setting, never its value. */ }
    if (!url || !["http:", "https:"].includes(url.protocol) || url.username || url.password ||
        url.pathname !== "/" || url.search || url.hash) {
      throw new Error("NEXT_PUBLIC_API_URL must be an HTTP(S) origin or / for the Firebase proxy.");
    }
  }

  return {
    output: "standalone",
    reactStrictMode: true,
    poweredByHeader: false,
    env: { NEXT_PUBLIC_API_URL: value },
  };
}
