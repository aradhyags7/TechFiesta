import { expect, test } from "@playwright/test";

/**
 * Live-mode browser E2E test for H-017 Stage C:
 * Case selection -> ReportMount -> Vite /api proxy -> persisted case report -> rendered UI.
 *
 * Requires the backend on STRATUM_API_URL (default http://127.0.0.1:8000)
 * seeded via `python -m stratum_api.dev_server --seed synthetic`.
 */
test("live case report loads from API, renders summary/evidence, and handles 404", async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });

  // 1. Verify the real API endpoint directly through Vite's /api proxy.
  const reportRes = await page.request.get("/api/v1/cases/SYN-CASE-1/report");
  expect(reportRes.status()).toBe(200);
  const report = (await reportRes.json()) as {
    schema_version: string;
    case_id: string;
    evidence_ids: string[];
    summary: string;
    generated_at: string;
  };
  expect(report.schema_version).toBe("1.0.0");
  expect(report.case_id).toBe("SYN-CASE-1");
  expect(report.summary.length).toBeGreaterThan(0);
  expect(report.evidence_ids.length).toBeGreaterThan(0);

  const missingRes = await page.request.get("/api/v1/cases/SYN-MISSING/report");
  expect(missingRes.status()).toBe(404);

  // 2. Load the app and switch to Live API mode.
  await page.goto("/command-center", { waitUntil: "domcontentloaded" });
  await page.locator("label").filter({ hasText: "Live API" }).click();
  await expect(page.getByRole("radio", { name: "Live API" })).toBeChecked();
  await expect(page.getByText("Synthetic fixture")).toHaveCount(0);

  // 3. Open the persisted case report in the UI via SPA navigation.
  const responsePromise = page.waitForResponse(
    (res) => res.url().includes("/api/v1/cases/SYN-CASE-1/report") && res.request().method() === "GET",
  );
  await page.evaluate(() => {
    window.history.pushState({}, "", "/reports?case_id=SYN-CASE-1");
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
  const uiRes = await responsePromise;
  expect(uiRes.status()).toBe(200);

  await expect(page.getByText(report.summary)).toBeVisible({ timeout: 15_000 });
  for (const id of report.evidence_ids) {
    await expect(page.getByText(id, { exact: true })).toBeVisible();
  }
  await expect(page.getByText("Synthetic fixture")).toHaveCount(0);

  // 4. Verify switching to a missing case URL after Live API reset shows no fixture fallback.
  await page.goto("/reports?case_id=SYN-MISSING", { waitUntil: "domcontentloaded" });
  await page.locator("label").filter({ hasText: "Live API" }).click();
  await expect(page.getByRole("radio", { name: "Live API" })).toBeChecked();
  await expect(page.getByText(report.summary)).toHaveCount(0);
  await expect(page.getByText("Synthetic fixture")).toHaveCount(0);

  expect(
    consoleErrors.filter((e) => e !== "Failed to load resource: the server responded with a status of 404 (Not Found)"),
  ).toEqual([]);
});
