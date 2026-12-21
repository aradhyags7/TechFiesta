import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "tests/visual",
  use: { baseURL: "http://localhost:5173", viewport: { width: 1440, height: 900 } },
  webServer: { command: "pnpm dev", url: "http://localhost:5173", reuseExistingServer: true },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
});
