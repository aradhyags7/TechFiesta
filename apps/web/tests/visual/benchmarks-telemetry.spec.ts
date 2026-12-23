/** Benchmarks, Telemetry and the report route in a real browser: supplied metrics drawn by ECharts, measured browser telemetry, the report check. */
import { expect, test, type Page } from "@playwright/test";

function watch(page: Page) {
  const problems: string[] = [];
  page.on("console", (m) => ["error", "warning"].includes(m.type()) && !/GL Driver/.test(m.text()) && problems.push(m.text()));
  page.on("pageerror", (e) => problems.push(e.message));
  return problems;
}
const fits = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);

for (const [width, height] of [[1440, 900], [1920, 1080]] as const) {
  test.describe(`at ${width}x${height}`, () => {
    test.use({ viewport: { width, height } });

    test("Benchmarks charts the supplied search metrics of the runs reached", async ({ page }) => {
      const problems = watch(page);
      await page.goto("/benchmarks?case_id=CASE-001");
      const table = page.getByRole("table", { name: "AFCE runs and search metrics" });
      await expect(table).toBeVisible({ timeout: 15_000 });
      await expect(table).toContainText("1,284");
      const counts = page.getByRole("img", { name: /^Explored and pruned per run, count\. SYN-R-002: explored 612, pruned 540; R-001: explored 1,284, pruned 1,101/ });
      await expect(counts.locator("canvas")).toHaveCount(1);
      await expect(page.getByRole("img", { name: /^Elapsed time per run, ms\. SYN-R-002: 19; R-001: 42/ }).locator("canvas")).toHaveCount(1);
      await expect(page.getByText(/^ML benchmark results .*Unavailable \(awaiting Harsh and Aradhya, H-016\)/)).toBeVisible();
      expect(await fits(page)).toBe(true);

      await page.getByRole("button", { name: /^S2 / }).click();
      await expect(table).not.toContainText("R-001");
      await expect(table).toContainText("SYN-R-002");
      await page.getByRole("button", { name: /^S1 / }).click();
      await expect(page.getByText("Unavailable: no AFCE run up to 10:15:00 UTC")).toBeVisible();
      expect(problems).toEqual([]);
    });

    test("Telemetry shows what this browser measured and what is not supplied", async ({ page }) => {
      const problems = watch(page);
      await page.goto("/telemetry?case_id=CASE-001");
      await expect(page.getByText("Measured in this browser", { exact: true })).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("img", { name: /^Frame rate, measured\. Latest: \d+ frames per second/ })).toBeVisible({ timeout: 10_000 });
      // Chromium reports long tasks and the JS heap.
      await expect(page.getByRole("img", { name: /^Used JS heap, measured\. Latest: \d+ MB/ })).toBeVisible();
      await expect(page.getByRole("img", { name: /^Long-task time per second, measured/ })).toBeVisible();
      await expect(page.getByText("Unavailable in this browser")).toHaveCount(0);
      await expect(page.getByText("Engine stream latency and throughput: Unavailable (awaiting Shrikar, H-015).")).toBeVisible();
      await expect(page.getByText(/^Event stream: offline \(fixture\)/)).toBeVisible();
      expect(await fits(page)).toBe(true);
      expect(problems).toEqual([]);
    });

    test("the report route checks the active case's report and never renders its content", async ({ page }) => {
      const problems = watch(page);
      await page.goto("/reports?case_id=CASE-001");
      await expect(page.getByText(/passes the investigation\/report check/)).toContainText("generated 2026-01-01 11:05:00 UTC, 4 evidence IDs", { timeout: 15_000 });
      await expect(page.getByText("Report view not mounted (awaiting Samruddhi, H-017).")).toBeVisible();
      await expect(page.getByText("SYNTHETIC fixture report, not produced by the report pipeline")).toHaveCount(0);
      await page.goto("/reports?case_id=CASE-002");
      await expect(page.getByText("No report supplied for CASE-002.")).toBeVisible({ timeout: 15_000 });
      expect(problems).toEqual([]);
    });
  });
}
