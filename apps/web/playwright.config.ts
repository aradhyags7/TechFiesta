import { defineConfig, devices } from "@playwright/test";

/**
 * The browser tests start their own dev server on a port of their own, never
 * 5173, where another project's server may be running. --strictPort and no reuse:
 * if the port is taken, the run fails instead of testing whatever answers there.
 * STRATUM_E2E_PORT picks another port. STRATUM_E2E_REUSE=1 reuses a server that
 * is already running there, and tests/visual/globalSetup.ts still refuses one
 * that is not this app.
 */
const PORT = Number(process.env.STRATUM_E2E_PORT || 5180);
const BASE = `http://localhost:${PORT}`;

export default defineConfig({
  testDir: "tests/visual",
  globalSetup: "./tests/visual/globalSetup.ts",
  use: { baseURL: BASE, viewport: { width: 1440, height: 900 } },
  webServer: {
    command: `pnpm exec vite --port ${PORT} --strictPort`,
    url: BASE,
    reuseExistingServer: process.env.STRATUM_E2E_REUSE === "1",
  },
  projects: [
    { name: "chromium", testIgnore: /homepage\.spec\.ts/, use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    // The homepage draws WebGL in software here, which takes the CPU other workers need:
    // it runs after the rest of the suite, on its own.
    { name: "homepage", testMatch: /homepage\.spec\.ts/, dependencies: ["chromium"], use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
  ],
});
