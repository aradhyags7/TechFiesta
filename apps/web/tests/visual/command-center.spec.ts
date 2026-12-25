/** Overview renderer, money movement, live charts and stream states in a real browser. */
import { expect, test, type Page } from "@playwright/test";

const overview = (page: Page) => page.getByTestId("cosmos-overview");
const inspector = (page: Page) => page.getByRole("complementary", { name: "Context inspector" });

/** The Command Center opens in 3D; these tests are about the 2D overview, in its Risk colouring. */
async function openCommandCenter(page: Page) {
  await page.goto("/command-center");
  await page.getByRole("button", { name: "2D", exact: true }).click();
  // The first load after the server starts is slow: 3.4 s here, longer on a busy or throttled laptop.
  await expect(overview(page)).toHaveAttribute("data-ready", "true", { timeout: 15_000 });
  await page.getByRole("radiogroup", { name: "Encoding mode" }).getByRole("radio", { name: "Risk" }).click();
}

/** Screen position of each labelled account, rounded to whole pixels. */
const labelPositions = (page: Page) =>
  page.evaluate(() =>
    Object.fromEntries(
      [...document.querySelectorAll<HTMLElement>("[data-account]")].map((el) => {
        const { x, y } = el.getBoundingClientRect();
        return [el.dataset.account!, [Math.round(x), Math.round(y)]];
      }),
    ),
  );

test("clicking an account in the WebGL graph selects it", async ({ page }) => {
  await openCommandCenter(page);
  const at = (await labelPositions(page))["B"]!;
  await page.mouse.move(at[0]!, at[1]!);
  await page.mouse.click(at[0]!, at[1]!);
  await expect(inspector(page).getByRole("heading", { name: "Account B" })).toBeVisible();
});

test("accounts stay put during a replay and every event is animated", async ({ page }) => {
  await openCommandCenter(page);
  const before = await labelPositions(page);
  expect(Object.keys(before)).toHaveLength(16);

  await page.getByLabel("Speed").selectOption("8");
  await page.getByRole("button", { name: "Run live demo", exact: true }).click();
  await expect(page.getByTestId("money-flow")).toHaveAttribute("data-last-event-id", /^evt-TX-/);
  await expect(page.getByText("status: ended")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByTestId("money-flow")).toHaveAttribute("data-last-event-id", "evt-TX-0017");
  await expect(page.getByTestId("money-flow")).toHaveAttribute("data-live-particles", "0");
  await expect(page.getByText("16 accounts · 17 tx (loaded)")).toBeVisible();
  expect(await labelPositions(page)).toEqual(before);
});

test("the account list selects with the keyboard", async ({ page }) => {
  await openCommandCenter(page);
  await page.getByRole("button", { name: "List", exact: true }).click();
  await page.getByRole("table", { name: "Accounts" }).getByRole("row", { name: /^C / }).focus();
  await page.keyboard.press("Enter");
  await expect(inspector(page).getByRole("heading", { name: "Account C" })).toBeVisible();
});

test("falls back to the SVG graph without WebGL2", async ({ page }) => {
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, type: string, ...rest: unknown[]) {
      return type === "webgl2" ? null : (original as (...a: unknown[]) => unknown).call(this, type, ...rest);
    } as typeof original;
  });
  await page.goto("/command-center");
  await page.getByRole("button", { name: "2D", exact: true }).click();
  await expect(page.getByTestId("svg-fallback")).toBeVisible();
  await expect(page.getByText("Simplified view: WebGL2 unavailable")).toBeVisible();
  await page.getByRole("button", { name: "Account B", exact: true }).click();
  await expect(inspector(page).getByRole("heading", { name: "Account B" })).toBeVisible();
});

test("falls back to the SVG graph when the GPU context is lost", async ({ page }) => {
  await openCommandCenter(page);
  await overview(page).locator("canvas").evaluate((c: HTMLCanvasElement) =>
    c.getContext("webgl2")!.getExtension("WEBGL_lose_context")!.loseContext(),
  );
  await expect(page.getByTestId("svg-fallback")).toBeVisible();
});

test("reduced motion turns the particles off", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openCommandCenter(page);
  await expect(page.getByTestId("money-flow")).toHaveCount(0);
});

test("live charts fill in during a replay without being rebuilt", async ({ page }) => {
  await page.goto("/live");
  await expect(page.getByText("No events received yet")).toBeVisible();
  await expect(page.getByText("display-only (loaded events)")).toHaveCount(2);

  await page.getByLabel("Speed").selectOption("4");
  await page.getByRole("button", { name: "Run live demo", exact: true }).click();
  const minutes = page.getByRole("img", { name: /^Transactions per minute/ });
  const rate = page.getByRole("img", { name: /^Event rate/ });
  await expect(minutes.locator("canvas")).toBeVisible();
  await expect(rate.locator("canvas")).toBeVisible();
  await minutes.locator("canvas").evaluate((c) => c.setAttribute("data-first", ""));
  const earlier = await minutes.getAttribute("aria-label");
  await expect(minutes).not.toHaveAttribute("aria-label", earlier!);
  await expect(minutes.locator("canvas[data-first]")).toBeVisible();

  await expect(page.getByText("status: ended")).toBeVisible({ timeout: 15_000 });
  await page.getByText("Show as table").first().click();
  await expect(page.getByRole("table", { name: /^Transactions per minute/ }).getByRole("row")).toHaveCount(18);
});

test("a lost stream is reported in the header and the view", async ({ page }) => {
  await openCommandCenter(page);
  // The fixture stream cannot fail, so set the state a real driver would report.
  await page.evaluate(async () => {
    const path = "/src/stores/playback.ts";
    const { usePlayback } = await import(/* @vite-ignore */ path);
    usePlayback.getState().setStatus("error");
  });
  await expect(page.getByText("Event stream disconnected.")).toBeVisible();
  await expect(page.locator("header").getByText("disconnected")).toBeVisible();
});

test("synthetic scores appear and change with the replay cursor", async ({ page }) => {
  await openCommandCenter(page);
  const label = page.locator('[data-account="B"]');
  await page.getByRole("button", { name: /^S1 / }).click();
  await expect(label).toHaveText("B · 0.55");
  const at = (await labelPositions(page))["B"]!;
  await page.mouse.move(at[0]!, at[1]!);
  await page.mouse.click(at[0]!, at[1]!);
  await expect(inspector(page).getByText("0.55")).toBeVisible();
  await expect(inspector(page).getByText("synthetic-fixture-0")).toBeVisible();

  await page.getByLabel("Speed").selectOption("8");
  await page.getByRole("button", { name: "Run live demo", exact: true }).click();
  await expect(page.getByText("status: ended")).toBeVisible({ timeout: 15_000 });
  await expect(label).toHaveText("B · 0.91"); // the clock runs on from the last transfer (10:58) to S3 (11:00)
  await expect(inspector(page).getByText("0.91")).toBeVisible();

  await page.getByRole("button", { name: /^S1 / }).click();
  await expect(label).toHaveText("B · 0.55");
  await expect(inspector(page).getByText("0.55")).toBeVisible();
});

test("every play after a seek delivers events", async ({ page }) => {
  const log: string[] = [];
  page.on("console", (m) => m.text().startsWith("[replay]") && log.push(`${m.type()} ${m.text()}`));
  await openCommandCenter(page);
  await page.getByLabel("Speed").selectOption("0.5"); // slow enough not to end during the test
  for (let i = 0; i < 4; i++) {
    await page.getByRole("button", { name: /^S1 / }).click();
    await expect(page.getByText("status: paused")).toBeVisible();
    await expect(page.getByText("events: 0")).toBeVisible();
    await page.getByRole("button", { name: "Run live demo", exact: true }).click();
    await expect(page.getByText(/^events: [1-9]/), log.join("\n")).toBeVisible();
    await page.getByRole("button", { name: "Pause" }).click();
  }
  // A seek made while playing loads the snapshot, then resumes by itself.
  await page.getByRole("button", { name: "Run live demo", exact: true }).click();
  for (let i = 0; i < 4; i++) {
    const generation = Number((await page.getByText(/^gen: \d+$/).textContent())!.slice(5));
    await page.getByRole("button", { name: /^S1 / }).click();
    await expect(page.getByText(`gen: ${generation + 1}`)).toBeVisible();
    await expect(page.getByText("status: playing")).toBeVisible();
    await expect(page.getByText(/^events: [1-9]/), log.join("\n")).toBeVisible();
  }
  expect(log.filter((l) => l.startsWith("warning"))).toEqual([]);
  expect(log.filter((l) => l.includes("-> playing"))).toHaveLength(9);
});

test("ring scores appear and rise as the replay reaches their snapshots", async ({ page }) => {
  await openCommandCenter(page);
  const scores = page.getByText(/^supplied score: /);
  const known = ["supplied score: 0.87", "supplied score: 0.61"];
  const earlier = ["supplied score: 0.64", "supplied score: 0.46"];
  const hidden = ["supplied score: Unavailable", "supplied score: Unavailable"];
  await expect(scores).toHaveText(known);
  await page.getByRole("button", { name: /^S1 / }).click();
  await expect(scores).toHaveText(hidden);
  await expect(page.getByText("CASE-001")).toBeVisible();
  await expect(page.getByText("CASE-002")).toBeVisible();
  await page.getByRole("button", { name: /^S2 / }).click();
  await expect(scores).toHaveText(earlier);
  await page.getByRole("button", { name: /^S3 / }).click();
  await expect(scores).toHaveText(known);
  await page.getByRole("button", { name: /^S1 / }).click();
  await expect(scores).toHaveText(hidden);
  await page.getByRole("button", { name: "Reset replay" }).click();
  await expect(scores).toHaveText(known);

  await page.getByLabel("Speed").selectOption("8");
  await page.getByRole("button", { name: "Run live demo", exact: true }).click();
  await expect(scores).toHaveText(hidden);
  await expect(page.getByText("status: ended")).toBeVisible({ timeout: 15_000 });
  await expect(scores).toHaveText(known); // the last event is 10:58, and the clock runs on to S3 at 11:00
});
