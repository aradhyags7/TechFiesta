import { expect, test } from "@playwright/test";

/**
 * Live-mode browser E2E smoke test exercising the Vite `/api` proxy
 * against a running `python -m stratum_api.dev_server --seed synthetic`.
 *
 * Requires the backend on STRATUM_API_URL (default http://127.0.0.1:8000)
 * and STRATUM_TEST_REVIEWER_ID set for Vite's dev-server proxy header injection.
 */
test("live API endpoints and UI work through Vite /api proxy", async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });

  // Load the app in real Chromium
  await page.goto("/command-center", { waitUntil: "domcontentloaded" });

  // 1. Cases list & detail via Vite /api proxy
  const casesRes = await page.request.get("/api/v1/cases");
  expect(casesRes.status()).toBe(200);
  const casesBody = await casesRes.json();
  expect(casesBody.schema_version).toBe("1.0.0");
  expect(casesBody.items.some((c: { case_id: string }) => c.case_id === "SYN-CASE-1")).toBe(true);

  const detailRes = await page.request.get("/api/v1/cases/SYN-CASE-1");
  expect(detailRes.status()).toBe(200);
  const detail = await detailRes.json();
  expect(detail.run_id).toBe("SYN-RUN-1");

  // 2. Snapshots & Risk scores (present vs missing)
  const snapsRes = await page.request.get("/api/v1/snapshots");
  expect(snapsRes.status()).toBe(200);
  const snaps = await snapsRes.json();
  expect(snaps.items[0].schema_version).toBe("1.0.0");
  expect(snaps.items[0].graph_id).toBeTruthy();

  const rsRes = await page.request.get(
    "/api/v1/risk-scores?dataset_id=SYN-DS-1&account_ids=SYN-ACCT-1,MISSING&as_of=2026-01-14T23:59:59Z",
  );
  expect(rsRes.status()).toBe(200);
  const rs = await rsRes.json();
  const byAcc = Object.fromEntries(rs.items.map((r: { account_id: string }) => [r.account_id, r]));
  expect(byAcc["SYN-ACCT-1"].status).toBe("present");
  expect(byAcc["MISSING"].status).toBe("missing");
  expect(byAcc["MISSING"].score).toBeNull();

  // 3. Feedback submit -> persisted audit event visible
  const fbRes = await page.request.post("/api/v1/cases/SYN-CASE-1/feedback", {
    data: { decision: "approve" },
  });
  expect(fbRes.status()).toBe(201);
  const audit = await fbRes.json();
  expect(audit.action).toBe("feedback.approve");

  const historyRes = await page.request.get("/api/v1/cases/SYN-CASE-1/audit-events");
  expect(historyRes.status()).toBe(200);
  const history = await historyRes.json();
  expect(history.items.some((e: { event_id: string }) => e.event_id === audit.event_id)).toBe(true);

  // 4. Event generations discovery
  const genRes = await page.request.get("/api/v1/events/generations");
  expect(genRes.status()).toBe(200);
  const gens = await genRes.json();
  expect(gens.items.length).toBeGreaterThanOrEqual(1);

  expect(consoleErrors).toEqual([]);
});
