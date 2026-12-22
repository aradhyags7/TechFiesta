/** The Lab in a real browser: the fixture-demo lifecycle, replay controls, and ground truth behind capture and toggle. */
import { expect, test, type Page } from "@playwright/test";

async function request(page: Page, seed: string) {
  const form = page.getByRole("form", { name: "Simulation configuration" });
  await form.getByLabel("scenario_id").fill("SCN-layered-01");
  await form.getByLabel(/^seed/).fill(seed);
  await form.getByLabel(/^event_count/).fill("17");
  await form.getByRole("button", { name: "Request simulation" }).press("Enter");
}

for (const [width, height] of [[1440, 900], [1920, 1080]] as const) {
  test.describe(`at ${width}x${height}`, () => {
    test.use({ viewport: { width, height } });

    test("shows a fixture demo, and reveals ground truth only after a capture and the toggle", async ({ page }) => {
      const problems: string[] = [];
      page.on("console", (m) => ["error", "warning"].includes(m.type()) && !/GL Driver/.test(m.text()) && problems.push(m.text()));
      page.on("pageerror", (e) => problems.push(e.message));
      await page.goto("/lab?case_id=CASE-001");
      await expect(page.getByText("Fixture demo: no backend job was started")).toBeVisible({ timeout: 15_000 });
      const toggle = page.getByRole("switch", { name: "Reveal ground truth (evaluation mode)" });
      await expect(toggle).toBeDisabled();

      await request(page, "8");
      await expect(page.getByRole("list", { name: "Request steps" })).toContainText("The fixture has no result for this configuration");
      await expect(page.getByRole("button", { name: "Play replay" })).toBeDisabled();

      await request(page, "7");
      await expect(page.getByRole("list", { name: "Request steps" })).toContainText("Synthetic result: scenario SCN-layered-01");
      await expect(page.getByRole("button", { name: "Play replay" })).toBeEnabled();
      await expect(toggle).toBeDisabled();

      await page.getByRole("button", { name: "Capture detection output" }).click();
      await expect(page.getByText(/^Captured with no replay running/)).toBeVisible();
      await toggle.focus();
      await page.keyboard.press("Space");
      const comparison = page.getByRole("region", { name: "Evaluation comparison" });
      await expect(comparison).toBeVisible();
      await expect(comparison.getByRole("list", { name: "Rings: ground truth" })).toContainText("SYN-C1also in the other list");
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

      await page.getByRole("button", { name: "Capture detection output again" }).click();
      await expect(toggle).not.toBeChecked();
      await expect(comparison).toHaveCount(0);

      await toggle.check();
      await expect(comparison).toBeVisible();
      // Navigation waits for the next view to load, so the Lab is left only once Network Explorer shows.
      await page.getByRole("link", { name: /Network Explorer/ }).first().click();
      await expect(page.getByRole("group", { name: /^Ring SYN-C1: \d+ accounts/ })).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("switch", { name: "Reveal ground truth (evaluation mode)" })).toHaveCount(0);
      await page.getByRole("link", { name: /Stratum Lab/ }).first().click();
      await expect(page.getByRole("switch", { name: "Reveal ground truth (evaluation mode)" })).not.toBeChecked();
      await expect(page.getByRole("region", { name: "Evaluation comparison" })).toHaveCount(0);
      expect(problems).toEqual([]);
    });
  });
}
