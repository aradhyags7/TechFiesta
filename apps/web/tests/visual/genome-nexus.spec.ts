/** Genome and Nexus in a real browser: supplied vectors on aligned bars, the ring meta-graph in cosmos.gl, keyboard picking, replay limits, opening a ring's case. */
import { expect, test, type Page } from "@playwright/test";

function watch(page: Page) {
  const problems: string[] = [];
  // cosmos.gl's own canvas ResizeObserver can report a benign "loop completed" notice.
  page.on("console", (m) => ["error", "warning"].includes(m.type()) && !/GL Driver|ResizeObserver loop/.test(m.text()) && problems.push(m.text()));
  page.on("pageerror", (e) => !/ResizeObserver loop/.test(e.message) && problems.push(e.message));
  return problems;
}
const fits = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);

for (const [width, height] of [[1440, 900], [1920, 1080]] as const) {
  test.describe(`at ${width}x${height}`, () => {
    test.use({ viewport: { width, height } });

    test("Genome lines up the supplied vectors with zero on the axis and unlabelled positions", async ({ page }) => {
      const problems = watch(page);
      await page.goto("/genome?case_id=CASE-001");
      const chart = page.getByRole("img", { name: /^Descriptor values, fixture-desc-0\. 5 positions for SYN-C1, SYN-C2\./ });
      await expect(chart).toBeVisible({ timeout: 15_000 });
      await expect(chart.locator("path")).toHaveCount(10);
      await expect(page.getByText("feature 5 (unlabelled)").first()).toBeVisible();
      await expect(page.getByText(/^Feature names, units and scale: not supplied/)).toBeVisible();
      await expect(page.getByText("SYN-C1 → SYN-C2")).toBeVisible();
      const box = await chart.boundingBox();
      expect(box!.x + box!.width).toBeLessThanOrEqual(width);
      expect(await fits(page)).toBe(true);

      // Keyboard: unpick SYN-C2; SYN-C1 keeps its colour and stays drawn.
      await page.getByRole("checkbox", { name: "Compare SYN-C2" }).focus();
      await page.keyboard.press("Space");
      await expect(page.getByRole("img", { name: /^Descriptor values, fixture-desc-0\. 5 positions for SYN-C1\./ })).toBeVisible();

      await page.getByText("Show as table").click();
      await expect(page.getByRole("table", { name: "Descriptor values, fixture-desc-0" })).toContainText("0.65");

      await page.getByRole("button", { name: /^S2 / }).click();
      await expect(page.getByText("Unavailable: no fingerprint up to 10:40:00 UTC")).toBeVisible();
      await page.getByRole("button", { name: /^S3 / }).click();
      await page.getByRole("button", { name: "Open CASE-002 in Network Explorer" }).click();
      await expect(page).toHaveURL(/\/explorer\?case_id=CASE-002/);
      await expect(page.getByText("case: CASE-002", { exact: true })).toBeVisible();
      expect(problems).toEqual([]);
    });

    test("Nexus draws the supplied ring links, picks rings by keyboard and opens a ring's case", async ({ page }) => {
      const problems = watch(page);
      await page.goto("/nexus?case_id=CASE-001");
      await expect(page.getByTestId("nexus-cosmos")).toHaveAttribute("data-ready", "true", { timeout: 15_000 });
      await expect(page.getByRole("group", { name: "Ring network: 2 rings, 2 supplied links" })).toBeVisible();
      await expect(page.getByRole("heading", { name: "Ring SYN-C1" })).toBeVisible();
      const legend = page.getByRole("list", { name: "Link legend" });
      await expect(legend).toContainText("Observed transfer · solid");
      await expect(legend).toContainText("Shared identifier (verified) · solid");
      await expect(legend).toContainText("Inferred similarity (lead) · dashed");
      expect(await fits(page)).toBe(true);

      await page.getByRole("button", { name: "Ring SYN-C2" }).focus();
      await page.keyboard.press("Enter");
      await expect(page.getByRole("heading", { name: "Ring SYN-C2" })).toBeVisible();
      await expect(page.getByLabel("SYN-C2 to SYN-C1, Observed transfer")).toContainText("EV-004");
      await expect(page.getByLabel("SYN-C1 to SYN-C2, Inferred similarity (lead)")).toContainText("No evidence listed");

      await page.getByRole("button", { name: "Show table" }).click();
      await expect(page.getByRole("table", { name: "Supplied ring links" })).toContainText("EV-004");
      await page.getByRole("button", { name: "Show graph" }).click();
      await expect(page.getByTestId("nexus-cosmos")).toHaveAttribute("data-ready", "true", { timeout: 15_000 });

      await page.getByRole("button", { name: /^S1 / }).click();
      await expect(page.getByText("Unavailable: no ring record up to 10:15:00 UTC")).toBeVisible();
      await page.getByRole("button", { name: /^S3 / }).click();
      await page.getByRole("button", { name: "Ring SYN-C2" }).click();
      await page.getByRole("button", { name: "Open CASE-002 in Network Explorer" }).click();
      await expect(page).toHaveURL(/\/explorer\?case_id=CASE-002/);
      await expect(page.getByText("case: CASE-002", { exact: true })).toBeVisible();
      expect(problems).toEqual([]);
    });
  });
}
