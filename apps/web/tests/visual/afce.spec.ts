/** AFCE view in a real browser. Extra records are injected into the synthetic fixture, never into the app. */
import { expect, test, type Page } from "@playwright/test";

const inspector = (page: Page) => page.getByRole("complementary", { name: "Context inspector" });
const diagram = (page: Page) => page.getByTestId("flow-diagram");
const allocations = (page: Page) => page.getByRole("table", { name: "Allocations" });
const runStatus = (page: Page) => page.getByRole("region", { name: "Run status" });
/** The focusable part of a band. Its group carries the opacity. */
const band = (page: Page, id: string) => page.locator(`[data-band="${id}"] path[role="button"]`);
const bandGroup = (page: Page, id: string) => page.locator(`[data-band="${id}"]`);

async function openAfce(page: Page) {
  await page.goto("/afce?case_id=CASE-001");
  await expect(diagram(page)).toBeVisible({ timeout: 15_000 });
}

/** Rewrites the fixture module as it is served, so a test can add synthetic records. */
const patchFixture = (page: Page, patch: (source: string) => string) =>
  page.route("**/src/mocks/fixtures/syntheticDemo.ts*", async (route) => {
    const response = await route.fetch();
    const before = await response.text();
    const body = patch(before);
    expect(body).not.toBe(before);
    await route.fulfill({ response, body });
  });

test("lays out the run in the worker without errors", async ({ page }) => {
  const problems: string[] = [];
  page.on("console", (m) => ["error", "warning"].includes(m.type()) && !/GL Driver/.test(m.text()) && problems.push(m.text()));
  page.on("pageerror", (e) => problems.push(e.message));
  const workers: string[] = [];
  page.on("worker", (w) => workers.push(w.url()));
  await openAfce(page);
  await expect(bandGroup(page, "TX-0003")).toBeVisible();
  expect(await diagram(page).locator("[data-band]").count()).toBe(7);
  expect(workers.some((url) => url.includes("layout.worker"))).toBe(true);
  await expect(runStatus(page)).toContainText(/run_id\s*R-001/);
  await expect(runStatus(page)).toContainText(/explored\s*1,284/);
  await expect(runStatus(page)).toContainText(/budget_exhausted\s*false/);
  expect(problems).toEqual([]);
});

test("selecting an allocation highlights its transfer and opens its evidence", async ({ page }) => {
  await openAfce(page);
  const row = allocations(page).getByRole("row", { name: /^AL-005/ });
  await row.focus();
  await page.keyboard.press("Enter");
  await expect(row).toHaveAttribute("aria-selected", "true");
  await expect(band(page, "TX-0011")).toHaveAttribute("aria-pressed", "true");
  await expect(bandGroup(page, "TX-0012")).toHaveAttribute("opacity", "0.15");
  await expect(inspector(page).getByRole("heading", { name: "AL-005" })).toBeVisible();
  await expect(inspector(page)).toContainText("₹2,35,000.00"); // observed
  await expect(inspector(page)).toContainText("₹1,80,000.00"); // attributed

  await inspector(page).getByRole("button", { name: /^EV-002/ }).click();
  await expect(inspector(page).getByRole("heading", { name: "EV-002" })).toBeVisible();
  // EV-002 names TX-0011 and TX-0012, so both are bright now.
  await expect(bandGroup(page, "TX-0012")).toHaveAttribute("opacity", "1");
  await expect(bandGroup(page, "TX-0003")).toHaveAttribute("opacity", "0.15");
});

test("bands show exact values and work from the keyboard", async ({ page }) => {
  await openAfce(page);
  await band(page, "TX-0005").focus();
  const tip = page.getByRole("tooltip");
  await expect(tip).toContainText("₹2,40,000.00");
  await expect(tip).toContainText("₹1,90,000.00");
  await expect(tip).toContainText("AL-002");
  await expect(band(page, "TX-0005")).toHaveAttribute("aria-label", /observed ₹2,40,000\.00, attributed ₹1,90,000\.00 \(AL-002\)/);
  await page.keyboard.press("Enter");
  await expect(inspector(page).getByRole("heading", { name: "AL-002" })).toBeVisible();
});

test("follows the replay: no run before 10:40, then the synthetic 10:40 run and its roles", async ({ page }) => {
  await openAfce(page);
  await page.getByRole("button", { name: /^S1 / }).click();
  await expect(page.getByText("No AFCE run up to 10:15:00 UTC")).toBeVisible();
  await expect(page.getByRole("banner")).toContainText("run: Unavailable");

  await page.getByRole("button", { name: /^S2 / }).click();
  await expect(runStatus(page)).toContainText(/run_id\s*SYN-R-002/);
  await expect(page.getByRole("banner")).toContainText("run: SYN-R-002");
  await expect(diagram(page).locator("[data-band]")).toHaveCount(5);
  const b = diagram(page).getByRole("button", { name: /^Account B/ });
  await b.focus();
  await page.keyboard.press("Enter");
  await expect(inspector(page)).toContainText("Distributor");
  await expect(inspector(page)).toContainText("0.64");
});

test("marks a partial run", async ({ page }) => {
  await patchFixture(page, (s) => s.replace(/(run_id: "R-001",[\s\S]*?budget_exhausted: )false/, "$1true"));
  await openAfce(page);
  await expect(runStatus(page)).toContainText("Partial run: search budget exhausted");
  await expect(runStatus(page)).toContainText(/budget_exhausted\s*true/);
  await expect(page.getByText("Partial run: the search budget ran out")).toBeVisible();
});

test("never adds up allocations that may be alternatives", async ({ page }) => {
  await patchFixture(page, (s) =>
    s
      // The module is served transformed, so match only what survives that.
      .replace('al("AL-002", "TX-0005",', 'al("SYN-AL-ALT", "TX-0005", 120000), al("AL-002", "TX-0005",')
      .replace(/"AL-006",\s*"AL-007"\s*\]/, '"AL-006", "AL-007", "SYN-AL-ALT"]'),
  );
  await openAfce(page);
  await expect(page.getByText(/^1 transfer has more than one allocation/)).toBeVisible();
  await expect(diagram(page)).toContainText("2 allocations, not combined");
  // No attributed strip on that band.
  await expect(bandGroup(page, "TX-0005").locator('path[stroke="#2dd4bf"]')).toHaveCount(0);
  await expect(allocations(page).getByRole("row", { name: /^SYN-AL-ALT/ })).toContainText("1 of 2 on this transfer, not combined");

  await band(page, "TX-0005").focus();
  await expect(page.getByRole("tooltip")).toContainText("Not combined");
  await expect(page.getByRole("tooltip")).toContainText("₹1,20,000.00");
  await page.keyboard.press("Enter");
  await expect(inspector(page).getByRole("heading", { name: "TX-0005" })).toBeVisible();
  await expect(inspector(page)).toContainText("2 allocations in run R-001");
  expect(await page.content()).not.toContain("3,10,000"); // 1,90,000 + 1,20,000
});
