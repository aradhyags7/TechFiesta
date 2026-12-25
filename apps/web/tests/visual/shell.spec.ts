/** Shell behaviour that needs a real browser: layout widths, drawers, reloads and focus. */
import { expect, test, type Page } from "@playwright/test";

const inspector = (page: Page) => page.getByRole("complementary", { name: "Context inspector" });
const nav = (page: Page) => page.getByRole("navigation", { name: "Workstation views" });

/** Nothing in the top or bottom bar may spill out of the window, or be squeezed out of its own box. */
async function expectNoOverflow(page: Page) {
  const spill = await page.evaluate(() =>
    ["header", "footer"].flatMap((tag) => {
      const el = document.querySelector(tag)!;
      const parts = [el, ...Array.from(el.children)].filter((c) => (c as HTMLElement).offsetParent !== null);
      return parts.filter((c) => c.scrollWidth > c.clientWidth).map((c) => (c === el ? tag : `${tag} > ${c.textContent?.trim().slice(0, 30)}`));
    }),
  );
  expect(spill).toEqual([]);
}

for (const [width, height] of [[1280, 800], [1366, 768], [1440, 900], [1920, 1080]] as const) {
  test(`docks the nav and inspector at ${width}x${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto("/explorer?case_id=CASE-001");
    await expect(page.getByText(/Ring SYN-C1/)).toBeVisible();
    await expect(nav(page)).toBeVisible();
    await expect(inspector(page)).toBeVisible();
    await expect(page.getByRole("button", { name: "Open navigation" })).toHaveCount(0);
    await expectNoOverflow(page);
  });
}

test.describe("below 1280px", () => {
  test.use({ viewport: { width: 1100, height: 800 } });

  test("starts with closed drawers, even from a deep link", async ({ page }) => {
    await page.goto("/explorer?case_id=CASE-001");
    await expect(page.getByText(/Ring SYN-C1/)).toBeVisible();
    await expect(nav(page)).toBeHidden();
    await expect(inspector(page)).toBeHidden();
    await expectNoOverflow(page);
  });

  test("the nav drawer changes view and closes", async ({ page }) => {
    await page.goto("/explorer?case_id=CASE-001");
    await page.getByRole("button", { name: "Open navigation" }).click();
    await nav(page).getByRole("link", { name: "Chronos" }).click();
    await expect(page).toHaveURL(/\/chronos\?case_id=CASE-001$/);
    await expect(nav(page)).toBeHidden();
  });

  test("the inspector drawer leaves the graph and replay usable", async ({ page }) => {
    await page.goto("/explorer?case_id=CASE-001");
    await expect(page.getByTestId("case-graph")).toHaveAttribute("data-ready", "true", { timeout: 15_000 });
    /** The marks are drawn on a canvas, so click where the account is. */
    const clickAccount = async (id: string) => {
      const box = (await page.getByRole("button", { name: `Account ${id}`, exact: true }).boundingBox())!;
      await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
    };
    await clickAccount("C");
    await expect(inspector(page).getByRole("heading", { name: "Account C" })).toBeVisible();
    // With the drawer still open.
    await clickAccount("B");
    await expect(inspector(page).getByRole("heading", { name: "Account B" })).toBeVisible();
    await page.getByRole("button", { name: "Run live demo", exact: true }).click();
    await expect(page.getByRole("button", { name: "Pause", exact: true })).toBeVisible();

    await inspector(page).getByRole("button", { name: "Close inspector" }).click();
    await expect(inspector(page)).toBeHidden();
    await expect(page.getByRole("button", { name: "Toggle inspector" })).toBeFocused();
  });

  test("widening the window docks both panels again", async ({ page }) => {
    await page.goto("/command-center");
    await expect(inspector(page)).toBeHidden();
    await page.setViewportSize({ width: 1280, height: 800 });
    await expect(nav(page)).toBeVisible();
    await expect(inspector(page)).toBeVisible();
  });
});

test("opening a case from the queue survives a reload", async ({ page }) => {
  await page.goto("/command-center");
  await page.getByRole("button", { name: "Open in Network Explorer" }).nth(1).click();
  await expect(page).toHaveURL(/\/explorer\?case_id=CASE-002$/);
  await expect(page.getByText(/Ring SYN-C2/)).toBeVisible();
  await expect(inspector(page).getByRole("heading", { name: "CASE-002" })).toBeVisible();
  await page.reload();
  await expect(page.getByText(/Ring SYN-C2/)).toBeVisible();
});

test("switching views while the Network Explorer is still loading keeps the case being opened", async ({ page }) => {
  // Hold the Network Explorer's code, as on a slow machine, until the test is done.
  let release!: () => void;
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route((url) => url.pathname.startsWith("/src/features/network-explorer/"), async (route) => {
    await held;
    await route.continue();
  });
  await page.goto("/command-center");
  await page.getByRole("button", { name: "Open in Network Explorer" }).first().click();
  await expect(page).toHaveURL(/\/explorer\?case_id=CASE-001$/);

  // The view has not loaded, and every view link already carries the case.
  const afce = nav(page).getByRole("link", { name: /AFCE Reconstruction/ });
  await expect(afce).toHaveAttribute("href", "/afce?case_id=CASE-001");
  await afce.click();
  await expect(page).toHaveURL(/\/afce\?case_id=CASE-001$/);
  await expect(page.getByText("case: CASE-001", { exact: true })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("region", { name: "Run status" })).toContainText(/run_id\s*R-001/, { timeout: 15_000 });
  release();
});

test("shortcuts work and stay out of the way of focused controls", async ({ page }) => {
  await page.goto("/?case_id=CASE-001");
  await expect(nav(page)).toBeVisible(); // keys only count once the app has mounted
  // The top bar reads "case: —" until the store has opened the case; only then can a link carry it.
  await expect(page.getByText("case: CASE-001", { exact: true })).toBeVisible();
  await page.keyboard.press("g");
  await page.keyboard.press("e");
  await expect(page).toHaveURL(/\/explorer\?case_id=CASE-001$/);

  await page.keyboard.press("?");
  const help = page.getByRole("dialog", { name: "Keyboard shortcuts" });
  await expect(help).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(help).toBeHidden();

  // Space on a focused graph node selects it and must not start the replay.
  await page.getByRole("button", { name: "Account E", exact: true }).focus();
  await page.keyboard.press("Space");
  await expect(inspector(page).getByRole("heading", { name: "Account E" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Run live demo", exact: true })).toBeVisible();
});

test("the Network Explorer shows the ring as recorded at the open snapshot", async ({ page }) => {
  await page.goto("/explorer?case_id=CASE-001");
  const account = (id: string) => page.getByRole("button", { name: `Account ${id}`, exact: true });
  await expect(page.getByText("Ring SYN-C1 · snapshot S3")).toBeVisible();
  await expect(account("F")).toBeVisible();
  await expect(account("Y3")).toBeVisible(); // one hop from F
  await page.getByRole("button", { name: /^S2 / }).click();
  await expect(page.getByText("Ring SYN-C1 · snapshot S2")).toBeVisible();
  await expect(account("E")).toBeVisible();
  await expect(account("Y3")).toHaveCount(0); // F is not in the ring yet
  await page.getByRole("button", { name: /^S1 / }).click();
  await expect(page.getByText("Ring SYN-C1 has no record up to 10:15:00 UTC")).toBeVisible();
});
