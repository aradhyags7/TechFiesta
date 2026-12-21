/**
 * Demo smoke test skeleton (plan §20). Extend per milestone.
 * Run: pnpm exec playwright install chromium && pnpm test:e2e
 */
import { expect, test } from "@playwright/test";

test("shell loads in synthetic mode and opens a case", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("STRATUM", { exact: true })).toBeVisible();
  await expect(page.getByText("Synthetic fixture")).toBeVisible();

  await page.getByRole("button", { name: "Play", exact: true }).click();
  await expect(page.getByRole("table", { name: "Transactions" })).toBeVisible();

  await page.getByRole("button", { name: "Open in Network Explorer" }).first().click();
  await expect(page).toHaveURL(/\/explorer\?case_id=CASE-001$/);
  await expect(page.getByText(/Ring SYN-C1/)).toBeVisible();
});
