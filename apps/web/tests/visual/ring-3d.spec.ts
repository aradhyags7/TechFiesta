/** 3D candidate-ring view in a real browser, on the default demo fixture (rings SYN-C1 and SYN-C2). */
import { expect, test, type Page } from "@playwright/test";

/** cosmos.gl's canvas ResizeObserver: the one known, harmless browser notice (see smoke.spec.ts). */
const KNOWN_NOTICE = "ResizeObserver loop completed with undelivered notifications.";

// Every test fails on any console error, uncaught exception or window error but that notice.
// The fallback test makes the 3D view fail on purpose and logs why; it is checked on its own.
let problems: string[] = [];
test.beforeEach(async ({ page }) => {
  problems = [];
  page.on("console", (m) => m.type() === "error" && m.text() !== KNOWN_NOTICE && problems.push(m.text()));
  page.on("pageerror", (e) => e.message !== KNOWN_NOTICE && problems.push(e.message));
  await page.addInitScript(() => {
    const w = window as unknown as { __ringErrors: string[] };
    w.__ringErrors = [];
    window.addEventListener("error", (e) => w.__ringErrors.push(e.message));
    window.addEventListener("unhandledrejection", (e) => w.__ringErrors.push(`unhandled rejection: ${String(e.reason)}`));
  });
});
test.afterEach(async ({ page }) => {
  const fromWindow = await page.evaluate(() => (window as unknown as { __ringErrors?: string[] }).__ringErrors ?? []).catch(() => []);
  expect([...problems, ...fromWindow.filter((m) => m !== KNOWN_NOTICE)]).toEqual([]);
});

const panel = (page: Page) => page.getByTestId("ring-3d");
const canvas = (page: Page) => panel(page).locator("canvas");
const inspector = (page: Page) => page.getByRole("complementary", { name: "Context inspector" });
const legend3d = (page: Page) => panel(page).locator("button[data-ring]");
const key2d = (page: Page) => page.getByTestId("cluster-key").locator("li[data-ring]");

async function openCommandCenter(page: Page) {
  await page.goto("/");
  await expect(page.getByTestId("cosmos-overview")).toHaveAttribute("data-ready", "true", { timeout: 15_000 });
}

async function open3d(page: Page) {
  await page.getByRole("button", { name: "3D", exact: true }).click();
  await expect(panel(page)).toHaveAttribute("data-ready", "true", { timeout: 15_000 });
}

/** Ring IDs and sizes, as one legend shows them. */
const rings = (items: ReturnType<typeof legend3d>) =>
  items.evaluateAll((els) => els.map((el) => `${el.getAttribute("data-ring")}:${el.getAttribute("data-size")}`));

/** Each ring's swatch colour, as one legend shows it. */
const swatches = (items: ReturnType<typeof legend3d>) =>
  items.evaluateAll((els) => els.map((el) => `${el.getAttribute("data-ring")}:${getComputedStyle(el.querySelector("span")!).backgroundColor}`));

/** Where an account is drawn, from the dev-only hook on the 3D canvas. */
const screenOf = (page: Page, id: string) =>
  canvas(page).evaluate((c, account) => {
    const at = (c as HTMLCanvasElement & { __toScreen?: (id: string) => number[] | null }).__toScreen?.(account);
    if (!at) return null;
    const r = c.getBoundingClientRect();
    return [r.left + at[0]!, r.top + at[1]!];
  }, id);

test("2D is the default and the 3D code loads only when 3D is opened", async ({ page }) => {
  // The view itself (dev: Ring3D.tsx, build: a Ring3D-<hash>.js chunk). Its small error boundary loads with the page.
  const isView = (u: string) => /\/Ring3D(\.tsx|-[\w-]+\.js)(\?|$)/.test(u);
  const scripts: string[] = [];
  page.on("request", (r) => scripts.push(r.url()));
  await openCommandCenter(page);
  await expect(page.getByRole("button", { name: "2D", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(panel(page)).toHaveCount(0);
  expect(scripts.filter(isView)).toEqual([]);
  await open3d(page);
  expect(scripts.filter(isView).length).toBeGreaterThan(0);
  await expect(legend3d(page)).toHaveText([/^Candidate ring A \(suspected\)/, /^Candidate ring B \(suspected\)/]);
  await expect(panel(page).getByText("Not in any candidate ring")).toBeVisible();
  await expect(canvas(page)).toHaveAttribute("aria-label", /suspected candidate rings/);
});

test("2D and 3D show the same rings at the same replay time, and none before its snapshot", async ({ page }) => {
  await openCommandCenter(page);
  await page.getByRole("radiogroup", { name: "Encoding mode" }).getByRole("radio", { name: "Rings" }).click();
  const check = async (expected: string[]) => {
    await page.getByRole("button", { name: "2D", exact: true }).click();
    await expect(page.getByTestId("cluster-key")).toBeVisible();
    await expect.poll(() => rings(key2d(page))).toEqual(expected);
    if (expected.length === 0) await expect(page.getByTestId("cluster-key")).toContainText("No candidate rings supplied at this time");
    await open3d(page);
    await expect.poll(() => rings(legend3d(page))).toEqual(expected);
    if (expected.length === 0) await expect(panel(page)).toContainText("No candidate rings supplied at this replay time");
  };
  await check(["SYN-C1:5", "SYN-C2:3"]); // no replay: the newest snapshot, S3
  await page.getByRole("button", { name: /^S1 / }).click(); // 10:15, before the first ring record (S2, 10:40)
  await check([]);
  await page.getByRole("button", { name: /^S2 / }).click();
  await check(["SYN-C1:4", "SYN-C2:3"]); // F joins SYN-C1 only in S3
  await page.getByRole("button", { name: /^S3 / }).click();
  await check(["SYN-C1:5", "SYN-C2:3"]);
});

test("a ring has the same colour in the 2D key and the 3D legend", async ({ page }) => {
  await openCommandCenter(page);
  await page.getByRole("radiogroup", { name: "Encoding mode" }).getByRole("radio", { name: "Rings" }).click();
  await expect(page.getByTestId("cluster-key")).toBeVisible();
  const two = await swatches(key2d(page));
  expect(two).toEqual(["SYN-C1:rgb(40, 180, 255)", "SYN-C2:rgb(180, 90, 255)"]);
  await open3d(page);
  expect(await swatches(legend3d(page))).toEqual(two);
});

test("the 2D / 3D buttons colour 2D by ring, so coming back from 3D shows the rings", async ({ page }) => {
  await openCommandCenter(page);
  const modes = page.getByRole("radiogroup", { name: "Encoding mode" });
  await expect(modes.getByRole("radio", { name: "Risk" })).toBeChecked(); // the page still opens in Risk
  await open3d(page);
  await page.getByRole("button", { name: "2D", exact: true }).click();
  await expect(modes.getByRole("radio", { name: "Rings" })).toBeChecked();
  await expect.poll(() => swatches(key2d(page))).toEqual(["SYN-C1:rgb(40, 180, 255)", "SYN-C2:rgb(180, 90, 255)"]);
  // Choosing another colouring afterwards still works.
  await modes.getByRole("radio", { name: "Risk" }).click();
  await expect(page.getByTestId("cluster-key")).toHaveCount(0);
});

test("hover lists the account's rings and a click opens it in the inspector", async ({ page }) => {
  await openCommandCenter(page);
  await open3d(page);
  await panel(page).getByRole("button", { name: "Pause" }).click();
  const at = await screenOf(page, "B");
  expect(at).not.toBeNull();
  await page.mouse.move(at![0]!, at![1]!);
  await expect(page.getByTestId("ring-3d-tooltip")).toContainText("Candidate ring A (suspected) · SYN-C1");
  await page.mouse.click(at![0]!, at![1]!);
  await expect(inspector(page).getByRole("heading", { name: "Account B" })).toBeVisible();
  // An account in no ring says so.
  const m = await screenOf(page, "M");
  await page.mouse.move(m![0]!, m![1]!);
  await expect(page.getByTestId("ring-3d-tooltip")).toContainText("Not in any candidate ring");
});

test("a legend item focuses its ring, and Reset view clears it", async ({ page }) => {
  await openCommandCenter(page);
  await open3d(page);
  const a = legend3d(page).first();
  await a.click();
  await expect(a).toHaveAttribute("aria-pressed", "true");
  await a.click();
  await expect(a).toHaveAttribute("aria-pressed", "false");
  await a.click();
  await panel(page).getByRole("button", { name: "Reset view" }).click();
  await expect(a).toHaveAttribute("aria-pressed", "false");
  await panel(page).getByRole("button", { name: "Legend" }).click();
  await expect(legend3d(page)).toHaveCount(0);
});

test("zoom and turn change the picture", async ({ page }) => {
  await openCommandCenter(page);
  await open3d(page);
  await panel(page).getByRole("button", { name: "Pause" }).click();
  const before = await screenOf(page, "B");
  await panel(page).getByRole("button", { name: "Zoom in" }).click();
  await expect.poll(() => screenOf(page, "B")).not.toEqual(before);
  const zoomed = await screenOf(page, "B");
  const box = (await canvas(page).boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + 40);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + 120, box.y + 60, { steps: 6 });
  await page.mouse.up();
  await expect.poll(() => screenOf(page, "B")).not.toEqual(zoomed);
});

test("with reduced motion the view does not spin until asked", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openCommandCenter(page);
  await open3d(page);
  await expect(panel(page).getByRole("button", { name: "Spin" })).toBeVisible();
  const at = await screenOf(page, "B");
  await page.waitForTimeout(600);
  expect(await screenOf(page, "B")).toEqual(at);
});

test("works from the keyboard, and the list view stays available", async ({ page }) => {
  await openCommandCenter(page);
  await page.getByRole("button", { name: "3D", exact: true }).focus();
  await page.keyboard.press("Enter");
  await expect(panel(page)).toHaveAttribute("data-ready", "true", { timeout: 15_000 });
  await canvas(page).focus();
  await expect(canvas(page)).toBeFocused();
  await panel(page).getByRole("button", { name: "Pause" }).click();
  await canvas(page).focus();
  const before = await screenOf(page, "B");
  await page.keyboard.press("ArrowRight");
  await expect.poll(() => screenOf(page, "B")).not.toEqual(before);
  const first = legend3d(page).first();
  await first.focus();
  await page.keyboard.press("Enter");
  await expect(first).toHaveAttribute("aria-pressed", "true");
  for (const name of await panel(page).getByRole("button").evaluateAll((els) => els.map((e) => e.textContent?.trim() ?? ""))) expect(name).not.toBe("");
  await page.getByRole("button", { name: "List", exact: true }).click();
  await expect(page.getByRole("table").first()).toBeVisible();
  await page.getByRole("button", { name: "Graph", exact: true }).click();
  await expect(panel(page)).toBeVisible();
});

test("if the 3D canvas cannot start, the 2D view comes back with a notice", async ({ page }) => {
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, type: string, ...rest: unknown[]) {
      if (type === "2d" && this.closest("[data-testid='ring-3d']")) return null;
      return (original as (...a: unknown[]) => unknown).call(this, type, ...rest);
    } as typeof original;
  });
  await openCommandCenter(page);
  await page.getByRole("button", { name: "3D", exact: true }).click();
  await expect(page.getByText("3D could not start here, so the 2D view is shown.")).toBeVisible();
  await expect(page.getByRole("button", { name: "2D", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("cosmos-overview")).toBeVisible();
});
