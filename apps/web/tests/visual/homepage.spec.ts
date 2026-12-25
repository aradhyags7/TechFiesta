/** The homepage at "/" (formerly /welcome): outside the workstation, offline, with a still-image fallback. */
import { expect, test, type Page } from "@playwright/test";

const root = (page: Page) => page.locator(".stratum-home");

async function chapter(page: Page, n: number) {
  await page.locator(`[data-chapter="${n}"]`).waitFor({ state: "attached" });
  await page.evaluate((i) => {
    const el = document.querySelector<HTMLElement>(`[data-chapter="${i}"]`)!;
    window.scrollTo(0, el.offsetTop + window.innerHeight * 0.175);
  }, n);
}

test('"/" renders the homepage outside the workstation', async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("STRATUM");
  await expect(page.getByText("Read the ground", { exact: true })).toBeVisible();
  await expect(page.getByText("Financial network investigation", { exact: true })).toBeVisible();
  await expect(page.getByText("Synthetic demo data").first()).toBeVisible();
  for (const name of ["Network", "Method", "Instruments"]) await expect(page.getByRole("button", { name, exact: true })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Workstation views" })).toHaveCount(0);
  for (const h of ["Pins mark accounts", "Drill where it matters", "Hills are communities", "Cross the site", "The line of inquiry", "Field instruments", "Break ground"])
    await expect(page.getByRole("heading", { name: h })).toHaveCount(1);
});

test("the menu shows its small STRATUM only after the hero has scrolled away, without moving", async ({ page }) => {
  await page.goto("/");
  const name = page.locator(".sh-nav strong");
  const menu = page.getByRole("button", { name: "Network", exact: true });
  await expect(menu).toBeVisible();
  // The menu's position depends on text widths: measure once the nav's own fonts have loaded.
  await page.evaluate(() => Promise.all(["400 15px", "600 19px", "400 14px"].map((f) => document.fonts.load(`${f} "Sofia Sans"`))));
  await expect.poll(() => page.evaluate(() => document.fonts.check('600 19px "Sofia Sans"'))).toBe(true);
  const before = await menu.boundingBox();
  await expect(name).toHaveCSS("opacity", "0", { timeout: 15_000 });
  await page.evaluate(() => window.scrollTo(0, window.innerHeight * 1.2));
  await expect(name).toHaveCSS("opacity", "1", { timeout: 15_000 }); // a CSS fade: slow while headless WebGL holds the main thread
  expect((await menu.boundingBox())!.x).toBe(before!.x);
  await page.evaluate(() => window.scrollTo(0, 0));
  await expect(name).toHaveCSS("opacity", "0", { timeout: 15_000 });
});

test('"/" is the homepage, Open workstation goes to the Command Center, and old /welcome and "/?case_id=" links still work', async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("link", { name: "Open workstation", exact: true })).toBeVisible();
  await expect(page).toHaveURL(/:\d+\/$/);
  await page.goto("/welcome");
  await expect(page).toHaveURL(/:\d+\/$/);
  await page.getByRole("link", { name: "Open workstation", exact: true }).click();
  await expect(page).toHaveURL(/\/command-center$/);
  await expect(page.getByRole("navigation", { name: "Workstation views" })).toBeVisible();
  await page.goto("/?case_id=CASE-001");
  await expect(page).toHaveURL(/\/command-center\?case_id=CASE-001$/);
  await expect(page.getByText("case: CASE-001", { exact: true })).toBeVisible();
});

test("account buttons open the right card, and Escape returns", async ({ page }) => {
  await page.goto("/");
  await chapter(page, 4);
  await page.getByRole("button", { name: "Account B", exact: true }).click();
  const card = page.getByRole("complementary", { name: "Account B" });
  await expect(card.getByRole("heading", { name: "Account B" })).toBeVisible();
  await expect(card.getByText("In candidate ring SYN-C1 (suspected), CASE-001")).toBeVisible();
  await expect(card.getByText("0.91")).toBeVisible();
  await page.getByRole("button", { name: "Account M", exact: true }).click();
  const m = page.getByRole("complementary", { name: "Account M" });
  await expect(m.getByText("TX-0008 (B to M, ₹2,000) was also traced. Exposure is not involvement.")).toBeVisible();
  await expect(m.getByText(/^In candidate ring/)).toHaveCount(0);
  await page.getByRole("button", { name: "Account A", exact: true }).click();
  await expect(page.getByRole("complementary", { name: "Account A" }).getByText("Unavailable")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.locator(".sh-card")).toHaveCount(0);
});

test("night falls between chapters 2 and 3 and lifts again, in both scroll directions", async ({ page }) => {
  test.setTimeout(120_000); // six light changes, each eased over frames, and headless WebGL draws about 1.5 frames a second
  await page.goto("/");
  await expect(root(page)).toHaveAttribute("data-scene", "live", { timeout: 20_000 });
  await chapter(page, 2);
  await expect(root(page)).not.toHaveClass(/dusk/, { timeout: 15_000 });
  await chapter(page, 3);
  await expect(root(page)).toHaveClass(/dusk/, { timeout: 15_000 });
  await expect.poll(() => root(page).evaluate((el) => el.style.getPropertyValue("--scene")), { timeout: 15_000 }).toBe("#1f241f");
  await chapter(page, 2);
  await expect(root(page)).not.toHaveClass(/dusk/, { timeout: 15_000 });
  await chapter(page, 4);
  await expect(root(page)).toHaveClass(/dusk/, { timeout: 15_000 });
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
  await expect(root(page)).not.toHaveClass(/dusk/, { timeout: 15_000 });
  await page.evaluate(() => window.scrollTo(0, 0));
  await expect.poll(() => root(page).evaluate((el) => el.style.getPropertyValue("--scene")), { timeout: 15_000 }).toBe("#a7ab9b");
});

test("without WebGL the still image, the text and the account card all work", async ({ page }) => {
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, type: string, ...rest: unknown[]) {
      return type.startsWith("webgl") ? null : (original as (...a: unknown[]) => unknown).call(this, type, ...rest);
    } as typeof original;
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.locator(".sh-stage canvas")).toHaveCount(0);
  await expect(root(page)).toHaveAttribute("data-scene", "still");
  expect(await page.locator(".sh-still").evaluate((el) => getComputedStyle(el).backgroundImage)).toContain("/homepage/survey-still.jpg");
  await chapter(page, 3);
  await expect(root(page)).not.toHaveClass(/dusk/, { timeout: 15_000 });
  await chapter(page, 4);
  await page.getByRole("button", { name: "Account E", exact: true }).click();
  await expect(page.getByRole("complementary", { name: "Account E" }).getByText("0.88")).toBeVisible();
});

test("with reduced motion the camera does not sway", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(root(page)).toHaveAttribute("data-scene", "live", { timeout: 20_000 });
  const stage = page.locator(".sh-stage");
  const frames = Number(await stage.getAttribute("data-frames"));
  const a = await stage.getAttribute("data-azimuth");
  await expect.poll(async () => Number(await stage.getAttribute("data-frames")), { timeout: 15_000 }).toBeGreaterThan(frames + 2);
  expect(await stage.getAttribute("data-azimuth")).toBe(a);
  // Light still follows the scroll, at once.
  await chapter(page, 3);
  await expect(root(page)).toHaveClass(/dusk/, { timeout: 15_000 });
});

test("works offline: no request leaves this server", async ({ page, baseURL }) => {
  const others: string[] = [];
  const host = new URL(baseURL!).host;
  page.on("request", (r) => {
    const u = new URL(r.url());
    if (u.protocol.startsWith("http") && u.host !== host) others.push(r.url());
  });
  await page.goto("/");
  await expect(root(page)).toHaveAttribute("data-scene", "live", { timeout: 20_000 });
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
  await page.waitForTimeout(500);
  expect(await page.evaluate(() => document.fonts.check('700 40px "Sofia Sans Extra Condensed"'))).toBe(true);
  expect(others).toEqual([]);
});

for (const [w, h] of [[390, 844], [768, 1024], [1440, 900], [1920, 1080]] as const) {
  test(`no sideways scroll at ${w}x${h}`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h });
    await page.goto("/");
    for (const y of [0, 0.3, 0.6, 1]) {
      await page.evaluate((f) => window.scrollTo(0, document.documentElement.scrollHeight * f), y);
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    }
  });
}
