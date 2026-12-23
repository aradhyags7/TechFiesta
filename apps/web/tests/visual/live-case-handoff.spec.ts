import { expect, test } from "@playwright/test";

test("opening a case link and selecting Live API restores the worker context", async ({ page }) => {
  const id = process.env.STRATUM_E2E_CASE_ID || "SYN-CASE-1";
  const url = encodeURIComponent(id);
  const res = await page.request.get(`/api/v1/cases/${url}`);
  expect(res.status()).toBe(200);
  const record = await res.json();
  expect(record.case_id).toBe(id);
  expect(record.run_id).toBeTruthy();
  expect(record.ring_ids.length).toBeGreaterThan(0);
  expect(record.evidence_ids.length).toBeGreaterThan(0);
  await page.goto(`/reports?case_id=${url}`);
  await page.getByText("Live API", { exact: true }).click();
  await expect(page.getByText(`run: ${record.run_id}`, { exact: true })).toBeVisible();
  await expect(page.getByText(`case: ${id}`, { exact: true })).toBeVisible();
  for (const key of [...record.ring_ids, ...record.evidence_ids]) {
    await expect(page.getByText(key, { exact: true }).first()).toBeVisible();
  }
});
