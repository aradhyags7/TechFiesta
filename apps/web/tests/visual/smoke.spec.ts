/**
 * The full demo path, in fixture mode, with no backend: docs/DEMO.md follows the
 * same steps. Views are reached by clicking the app's own links, never by reloading,
 * so the replay and the open case carry over as they do in the demo.
 *
 * Fails on: any request to /api (the demo needs no server), any console error or
 * page error except cosmos.gl's known ResizeObserver notice (matched exactly),
 * ground truth outside the Lab's evaluation mode, and records later than the
 * replay cursor after a seek back.
 */
import { expect, test, type Page } from "@playwright/test";

/** cosmos.gl's canvas ResizeObserver: the one known, harmless browser notice. */
const KNOWN_NOTICE = "ResizeObserver loop completed with undelivered notifications.";

/**
 * Every error the page reports: console errors, uncaught exceptions, and window
 * "error" and "unhandledrejection" events (the ResizeObserver notice arrives only
 * as a window error event, which Playwright's pageerror does not report).
 */
async function watch(page: Page) {
  const errors: string[] = [];
  const warnings: string[] = [];
  const api: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error" && m.text() !== KNOWN_NOTICE) errors.push(m.text());
    if (m.type() === "warning") warnings.push(m.text());
  });
  page.on("pageerror", (e) => e.message !== KNOWN_NOTICE && errors.push(e.message));
  await page.addInitScript(() => {
    const w = window as unknown as { __demoErrors: string[] };
    w.__demoErrors = [];
    window.addEventListener("error", (e) => w.__demoErrors.push(e.message));
    window.addEventListener("unhandledrejection", (e) => w.__demoErrors.push(`unhandled rejection: ${String(e.reason)}`));
  });
  const windowErrors = async () =>
    (await page.evaluate(() => (window as unknown as { __demoErrors: string[] }).__demoErrors)).filter((m) => m !== KNOWN_NOTICE);
  return { errors, warnings, api, windowErrors };
}

const footer = (page: Page) => page.getByRole("contentinfo", { name: "Playback controls" });
const inspector = (page: Page) => page.getByRole("complementary", { name: "Context inspector" });
const nav = (page: Page, name: RegExp) => page.getByRole("navigation", { name: "Workstation views" }).getByRole("link", { name });
const generation = async (page: Page) => Number((await footer(page).getByText(/^gen: \d+$/).textContent())!.replace("gen: ", ""));
const fits = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);

/** Ground truth is withheld everywhere but the Lab's evaluation mode. */
async function noGroundTruth(page: Page) {
  await expect(page.getByRole("region", { name: "Evaluation comparison" })).toHaveCount(0);
  await expect(page.getByText(/ground truth/i)).toHaveCount(0);
}

async function requestSimulation(page: Page, seed: string) {
  const form = page.getByRole("form", { name: "Simulation configuration" });
  await form.getByLabel("scenario_id").fill("SCN-layered-01");
  await form.getByLabel(/^seed/).fill(seed);
  await form.getByLabel(/^event_count/).fill("17");
  await form.getByRole("button", { name: "Request simulation" }).click();
}

async function submitScenario(page: Page, accounts: string[]) {
  const form = page.getByRole("form", { name: "Pick accounts to exclude" });
  for (const a of accounts) await form.getByRole("checkbox", { name: new RegExp(`^${a}(, in ring)?$`) }).check();
  await form.getByRole("button", { name: "Review request" }).click();
  await page.getByRole("group", { name: "Review request" }).getByRole("button", { name: "Submit scenario" }).click();
}

for (const [width, height] of [[1440, 900], [1920, 1080]] as const) {
  test.describe(`at ${width}x${height}`, () => {
    test.use({ viewport: { width, height } });

    test("the demo path runs in fixture mode with no backend, missing data shown, nothing stale", async ({ page }) => {
      test.setTimeout(180_000);
      const seen = await watch(page);
      // Only the API's own paths: the app's modules live under /src/api/ in dev.
      await page.route((url) => url.pathname.startsWith("/api/"), (route) => {
        seen.api.push(route.request().url());
        return route.abort();
      });

      // 0. Fixture mode is the default.
      await page.goto("/command-center");
      await expect(page.getByText("Synthetic fixture")).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("radio", { name: "Fixture" })).toBeChecked();

      // 1. Lab: a fixture demo; a configuration without a fixture result says so.
      await nav(page, /Stratum Lab/).click();
      await expect(page.getByText("Fixture demo: no backend job was started")).toBeVisible({ timeout: 15_000 });
      await requestSimulation(page, "8");
      await expect(page.getByRole("list", { name: "Request steps" })).toContainText("The fixture has no result for this configuration");
      await requestSimulation(page, "7");
      await expect(page.getByRole("list", { name: "Request steps" })).toContainText("Synthetic result: scenario SCN-layered-01");
      await expect(page.getByRole("switch", { name: "Reveal ground truth (evaluation mode)" })).toBeDisabled();
      await expect(page.getByRole("region", { name: "Evaluation comparison" })).toHaveCount(0);

      // 2. Replay to the end: 17 transfers, then the clock runs on to 11:00.
      await page.getByLabel("Speed").selectOption("8");
      await page.getByRole("button", { name: "Play replay" }).click();
      await expect(footer(page).getByText("status: ended")).toBeVisible({ timeout: 30_000 });
      await expect(footer(page).getByText("as-of: 11:00:00 UTC")).toBeVisible();
      await expect(footer(page).getByText("events: 17")).toBeVisible();

      // 3. Case: open CASE-001 from the Command Center.
      await nav(page, /Command Center/).click();
      await page.getByRole("button", { name: "Open in Network Explorer" }).first().click();
      await expect(page).toHaveURL(/\/explorer\?case_id=CASE-001$/);
      await expect(page.getByText("case: CASE-001", { exact: true })).toBeVisible();
      await expect(page.getByRole("group", { name: /^Ring SYN-C1: \d+ accounts/ })).toBeVisible({ timeout: 15_000 });
      await noGroundTruth(page);

      // 4. AFCE: the 11:00 run; observed and attributed amounts stay apart.
      await nav(page, /AFCE Reconstruction/).click();
      await expect(page.getByTestId("flow-diagram")).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("region", { name: "Run status" })).toContainText(/run_id\s*R-001/);
      await page.getByRole("table", { name: "Allocations" }).getByRole("row", { name: /^AL-005/ }).click();
      await expect(inspector(page).getByRole("heading", { name: "AL-005" })).toBeVisible();
      await expect(inspector(page)).toContainText("₹2,35,000.00"); // observed
      await expect(inspector(page)).toContainText("₹1,80,000.00"); // attributed

      // 5. Roles, then Aegis: an account with no role says so; exposure is not involvement.
      await nav(page, /Spectra Roles/).click();
      await expect(page.getByTestId("case-graph")).toHaveAttribute("data-ready", "true", { timeout: 15_000 });
      await expect(page.getByRole("table", { name: "Roles in ring SYN-C1 by snapshot" }).getByRole("button", { name: "Select role Unknown" })).toBeVisible();
      await page.getByRole("button", { name: "Table", exact: true }).click();
      await expect(page.getByRole("table", { name: "Accounts and roles" }).getByRole("row", { name: /^Y3 / })).toContainText("— No role supplied");
      await nav(page, /Aegis Bystanders/).click();
      await expect(page.getByTestId("case-graph")).toHaveAttribute("data-ready", "true", { timeout: 15_000 });
      await expect(page.getByRole("button", { name: "Account M, exposure ₹2,000.00, review required" })).toHaveCount(1);
      await expect(page.getByRole("list", { name: "Bystander assessments" })).toContainText("Exposure is not involvement.");
      await noGroundTruth(page);

      // 6. Chronos: at S3, then seek back to S2. Everything later than 10:40 goes.
      await nav(page, /Chronos/).click();
      const graph = page.getByRole("group", { name: /^Ring SYN-C1 at snapshot/ });
      await expect(graph).toHaveAttribute("aria-label", /at snapshot S3: \d+ accounts/, { timeout: 15_000 });
      await expect(page.getByRole("button", { name: "Account F", exact: true })).toHaveCount(1);
      await expect(page.getByText("run R-001")).toBeVisible();
      const before = await generation(page);
      await page.getByRole("button", { name: /^Seek to snapshot S2,/ }).click();
      await expect(graph).toHaveAttribute("aria-label", /at snapshot S2: \d+ accounts/);
      await expect(footer(page).getByText(`gen: ${before + 1}`)).toBeVisible();
      await expect(footer(page).getByText("as-of: 10:40:00 UTC")).toBeVisible();
      await expect(page.getByRole("button", { name: "Account F", exact: true })).toHaveCount(0);
      await expect(page.getByText("run SYN-R-002")).toBeVisible();
      await expect(page.getByTestId("chronos-timeline").locator('[data-transfer="TX-0014"]')).toHaveCount(0); // 10:44
      await page.getByRole("button", { name: "Table", exact: true }).nth(1).click();
      const rows = await page.getByRole("table", { name: "Transactions" }).getByRole("row").allTextContents();
      expect(rows.some((r) => r.includes("TX-0014") || r.includes("TX-0015"))).toBe(false);
      expect(rows.some((r) => r.includes("TX-0012"))).toBe(true);

      // 7. Prism at S2: the earlier run's baseline, and no supplied result for it.
      await nav(page, /Prism/).click();
      await expect(page.getByRole("group", { name: /^Baseline run SYN-R-002: \d+ accounts/ })).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("group", { name: /^Hypothetical scenario/ })).toHaveCount(0);
      await submitScenario(page, ["M"]);
      await expect(page.getByText("Unavailable", { exact: true }).first()).toBeVisible();
      await expect(page.getByText(/No counterfactual result for run SYN-R-002 excluding M/)).toBeVisible();
      await expect(page.getByRole("group", { name: /^Hypothetical scenario/ })).toHaveCount(0);

      // 8. Move the replay to S3 (11:00, run R-001): the same selection has a fixture result.
      await footer(page).getByRole("button", { name: /^S3 · 11:00:00 UTC/ }).click();
      await expect(footer(page).getByText("as-of: 11:00:00 UTC")).toBeVisible();
      await expect(page.getByRole("group", { name: /^Baseline run R-001: \d+ accounts/ })).toBeVisible({ timeout: 15_000 });
      await submitScenario(page, ["M"]);
      await expect(page.getByRole("group", { name: /^Hypothetical scenario SYN-CF-\d+, simulated run SYN-R-901: \d+ accounts/ })).toBeVisible({ timeout: 15_000 });
      await expect(page.getByText("Hypothetical · simulated · synthetic").first()).toBeVisible();
      await expect(page.getByText(/No counterfactual result for run R-001/)).toHaveCount(0);

      // 9. Genome and Nexus: supplied fingerprints and ring links only.
      await nav(page, /Genome/).click();
      await expect(page.getByRole("img", { name: /^Descriptor values, fixture-desc-0\./ })).toBeVisible({ timeout: 15_000 });
      await expect(page.getByText(/^Feature names, units and scale: not supplied/)).toBeVisible();
      await nav(page, /Nexus/).click();
      await expect(page.getByTestId("nexus-cosmos")).toHaveAttribute("data-ready", "true", { timeout: 15_000 });
      await expect(page.getByRole("group", { name: "Ring network: 2 rings, 2 supplied links" })).toBeVisible();
      await noGroundTruth(page);

      // 10. Report: Samruddhi's view shows the checked report.
      await nav(page, /^Report$/).click();
      await expect(page.getByText("Generated 2026-01-01 11:05:00 UTC", { exact: true })).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("heading", { name: "Evidence ledger (4 IDs)" })).toBeVisible();
      await expect(page.getByText("Report view not mounted (awaiting Samruddhi, H-017).")).toHaveCount(0);

      expect(await fits(page)).toBe(true);
      expect(seen.api, "requests to /api: the demo must need no backend").toEqual([]);
      expect(seen.errors, "console errors and uncaught exceptions").toEqual([]);
      expect(await seen.windowErrors(), "window error and unhandledrejection events").toEqual([]);
      if (seen.warnings.length) test.info().annotations.push({ type: "console warnings (not failing)", description: [...new Set(seen.warnings)].join("\n") });
    });
  });
}
