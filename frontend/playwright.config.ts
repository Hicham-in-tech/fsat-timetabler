import { defineConfig } from "@playwright/test";

// Runs against a server that serves the built UI (`make e2e`). Uses the installed Edge: no browser download.
export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  workers: 1,
  use: {
    baseURL: process.env.FSAT_E2E_URL ?? "http://127.0.0.1:8000",
    channel: process.env.FSAT_E2E_CHANNEL ?? "msedge",
    viewport: { width: 1600, height: 1000 },
    screenshot: "only-on-failure",
  },
});
