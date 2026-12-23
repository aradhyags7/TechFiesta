/** Chronos in a real browser: the timeline, its controls and the G6 graph of the snapshot reached. */
import { expect, test, type Page } from "@playwright/test";

const timeline = (page: Page) => page.getByTestId("chronos-timeline");
const graph = (page: Page) => page.getByRole("group", { name: /^Ring SYN-C1 at snapshot/ });
const mark = (page: Page, id: string) => page.getByRole("button", { name: new RegExp(`^Seek to snapshot ${id},`) });

async function openChronos(page: Page) {
  await page.goto("/chronos?case_id=CASE-001");
  await expect(timeline(page)).toBeVisible({ timeout: 15_000 });
  await expect(page.getByTestId("case-graph")).toHaveAttribute("data-ready", "true", { timeout: 15_000 });
}

test("seeking backwards removes later accounts and transfers from the graph", async ({ page }) => {
  const problems: string[] = [];
  page.on("console", (m) => ["error", "warning"].includes(m.type()) && !/GL Driver/.test(m.text()) && problems.push(m.text()));
  page.on("pageerror", (e) => problems.push(e.message));
  await openChronos(page);

  await mark(page, "S3").click();
  await expect(graph(page)).toHaveAttribute("aria-label", /at snapshot S3: \d+ accounts/);
  await expect(page.getByRole("button", { name: "Account F", exact: true })).toHaveCount(1);
  await expect(page.getByText("run R-001")).toBeVisible();

  await mark(page, "S2").click();
  await expect(graph(page)).toHaveAttribute("aria-label", /at snapshot S2: \d+ accounts/);
  await expect(page.getByRole("button", { name: "Account F", exact: true })).toHaveCount(0);
  await expect(page.getByText("run SYN-R-002")).toBeVisible();
  await expect(timeline(page).locator('[data-transfer="TX-0014"]')).toHaveCount(0); // 10:44
  await page.getByRole("button", { name: "Table", exact: true }).nth(1).click();
  const ids = await page.getByRole("table", { name: "Transactions" }).getByRole("row").allTextContents();
  expect(ids.some((r) => r.includes("TX-0015") || r.includes("TX-0014"))).toBe(false);
  expect(ids.some((r) => r.includes("TX-0012"))).toBe(true);
  expect(problems).toEqual([]);
});

test("the timeline works from the keyboard and hides emergence until it is detected", async ({ page }) => {
  await openChronos(page);
  await expect(page.getByRole("img", { name: /^Estimated emergence 10:00:00 UTC/ })).toBeVisible();
  await expect(page.getByRole("img", { name: /^Detected 10:40:00 UTC/ })).toBeVisible();

  await mark(page, "S1").focus();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("emergence-note")).toHaveText("Emergence: not yet detected at 10:15:00 UTC");
  await expect(page.getByTestId("emergence-marks")).toHaveCount(0);
  await expect(page.getByText("Ring SYN-C1 has no record at snapshot S1")).toBeVisible();
  await expect(mark(page, "S1")).toHaveAttribute("aria-pressed", "true");

  await page.getByRole("button", { name: "Step forward to S2" }).click();
  await expect(page.getByTestId("emergence-marks")).toBeVisible();
  await expect(mark(page, "S2")).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Table", exact: true }).first().click();
  await expect(page.getByRole("table", { name: "Timeline" })).toContainText("Estimated emergence");
});

test("Play from Chronos steps the graph snapshot by snapshot and ends at the last one", async ({ page }) => {
  await openChronos(page);
  await mark(page, "S1").click();
  await page.getByLabel("Speed").selectOption("2"); // S2 then lasts 1.5 s, long enough to see
  await page.getByRole("button", { name: "Play replay" }).click();
  await expect(graph(page)).toHaveAttribute("aria-label", /at snapshot S2:/, { timeout: 15_000 });
  await expect(page.getByText("status: ended")).toBeVisible({ timeout: 15_000 });
  await expect(graph(page)).toHaveAttribute("aria-label", /at snapshot S3:/);
  await expect(page.getByTestId("timeline-cursor")).toHaveCount(1); // a 0-px-wide line, so not "visible" to Playwright
  await expect(page.getByRole("button", { name: "Play replay" })).toBeDisabled();
});
