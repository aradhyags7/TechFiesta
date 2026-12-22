/** Prism in a real browser: keyboard scenario building, two G6 graphs, Unavailable, and a scenario tied to its run. */
import { expect, test, type Page } from "@playwright/test";

const baseline = (page: Page) => page.getByRole("group", { name: /^Baseline run R-001: \d+ accounts/ });
const hypothetical = (page: Page, id: string, run: string) =>
  page.getByRole("group", { name: new RegExp(`^Hypothetical scenario ${id}, simulated run ${run}: \\d+ accounts`) });

async function pickAndSubmit(page: Page, accounts: string[]) {
  const form = page.getByRole("form", { name: "Pick accounts to exclude" });
  for (const a of accounts) {
    await form.getByRole("checkbox", { name: new RegExp(`^${a}(, in ring)?$`) }).focus();
    await page.keyboard.press("Space");
  }
  await form.getByRole("button", { name: "Review request" }).focus();
  await page.keyboard.press("Enter");
  const review = page.getByRole("group", { name: "Review request" });
  await expect(review).toBeFocused();
  await review.getByRole("button", { name: "Submit scenario" }).focus();
  await page.keyboard.press("Enter");
}

for (const [width, height] of [[1440, 900], [1920, 1080]] as const) {
  test.describe(`at ${width}x${height}`, () => {
    test.use({ viewport: { width, height } });

    test("builds scenarios by keyboard and shows only supplied results, against their own run", async ({ page }) => {
      const problems: string[] = [];
      page.on("console", (m) => ["error", "warning"].includes(m.type()) && !/GL Driver/.test(m.text()) && problems.push(m.text()));
      page.on("pageerror", (e) => problems.push(e.message));
      await page.goto("/prism?case_id=CASE-001");
      await expect(baseline(page)).toBeVisible({ timeout: 15_000 });
      await expect(page.getByTestId("case-graph").first()).toHaveAttribute("data-ready", "true", { timeout: 15_000 });

      await pickAndSubmit(page, ["M"]);
      await expect(hypothetical(page, "SYN-CF-1", "SYN-R-901")).toBeVisible();
      await expect(page.getByTestId("case-graph")).toHaveCount(2);
      await expect(page.getByTestId("case-graph").nth(1)).toHaveAttribute("data-ready", "true", { timeout: 15_000 });
      await expect(page.getByRole("button", { name: "Account M, excluded and listed as affected in scenario SYN-CF-1" })).toHaveCount(1);
      await expect(page.getByText("Hypothetical · simulated · synthetic").first()).toBeVisible();
      await expect(page.getByLabel("Counterfactual result")).toContainText("Not supplied");

      // Both graphs fit side by side, inside the window.
      const [a, b] = [await baseline(page).boundingBox(), await hypothetical(page, "SYN-CF-1", "SYN-R-901").boundingBox()];
      expect(a!.width).toBeGreaterThan(250);
      expect(b!.x).toBeGreaterThan(a!.x + a!.width - 1);
      expect(b!.x + b!.width).toBeLessThanOrEqual(width);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

      await pickAndSubmit(page, ["C", "D"]);
      await expect(page.getByText("Unavailable", { exact: true }).first()).toBeVisible();
      await expect(page.getByText(/No counterfactual result for run R-001 excluding C, D/)).toBeVisible();
      await expect(page.getByTestId("case-graph")).toHaveCount(1);

      await page.getByRole("list", { name: "Scenarios" }).getByRole("button", { name: /^SYN-CF-1/ }).click();
      await expect(hypothetical(page, "SYN-CF-1", "SYN-R-901")).toBeVisible();

      await page.getByRole("button", { name: /^S2 / }).click();
      await expect(page.getByText("Scenario SYN-CF-1 belongs to run R-001")).toBeVisible();
      await expect(page.getByRole("group", { name: /^Baseline run SYN-R-002/ })).toBeVisible();
      await expect(page.getByRole("group", { name: /^Hypothetical scenario/ })).toHaveCount(0);
      expect(problems).toEqual([]);
    });
  });
}
