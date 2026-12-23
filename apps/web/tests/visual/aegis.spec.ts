/** Aegis in a real browser: the exposure layer and panel, the review, and the run it follows. */
import { expect, test, type Page } from "@playwright/test";

const panel = (page: Page) => page.getByRole("list", { name: "Bystander assessments" });

async function openAegis(page: Page) {
  await page.goto("/aegis?case_id=CASE-001");
  await expect(page.getByTestId("case-graph")).toHaveAttribute("data-ready", "true", { timeout: 15_000 });
}

test("shows exposure on the graph and in the panel, and records a decision on the case only", async ({ page }) => {
  const problems: string[] = [];
  page.on("console", (m) => ["error", "warning"].includes(m.type()) && !/GL Driver/.test(m.text()) && problems.push(m.text()));
  page.on("pageerror", (e) => problems.push(e.message));
  await openAegis(page);
  await expect(page.getByRole("button", { name: "Account M, exposure ₹2,000.00, review required" })).toHaveCount(1);
  await expect(panel(page)).toContainText("₹2,000.00");
  await expect(panel(page)).toContainText("R-001");
  await expect(panel(page)).toContainText("Review required");
  await expect(panel(page)).toContainText("EV-005 · unresolved reference");
  await expect(panel(page)).toContainText("Exposure is not involvement. It does not show that this account took part.");

  const form = page.getByRole("form", { name: "Reviewer decision" });
  await expect(form).toContainText("This is a decision on case CASE-001, not on bystander account M. No account action is taken.");
  await form.getByLabel("Reviewer ID").fill("reviewer-demo");
  await form.getByLabel("Clear").check();
  await form.getByRole("button", { name: "Record decision" }).click();
  await expect(form.getByRole("status")).toContainText("feedback:clear");
  expect(page.url()).not.toContain("reviewer-demo");
  expect(problems).toEqual([]);
});

test("after Play ends, the 11:00 run's exposure appears without a click", async ({ page }) => {
  const log: string[] = [];
  page.on("console", (m) => m.text().startsWith("[replay]") && log.push(`${m.type()} ${m.text()}`));
  await openAegis(page);
  await page.getByRole("button", { name: /^S2 / }).click();
  await expect(page.getByText("No bystander assessment in run SYN-R-002")).toBeVisible();
  await expect(page.getByRole("form", { name: "Reviewer decision" })).toHaveCount(0);

  await page.getByLabel("Speed").selectOption("8");
  await page.getByRole("button", { name: "Run live demo", exact: true }).click();
  await expect(page.getByText("status: ended")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("as-of: 11:00:00 UTC")).toBeVisible();
  await expect(panel(page)).toContainText("Account M");
  await expect(page.getByRole("button", { name: "Account M, exposure ₹2,000.00, review required" })).toHaveCount(1);
  expect(log.filter((l) => l.startsWith("warning"))).toEqual([]);
});
