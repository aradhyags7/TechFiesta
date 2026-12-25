/** Case graph and Investigations in a real browser. Extra records are injected into the synthetic fixture, never into the app. */
import { expect, test, type Page } from "@playwright/test";

const inspector = (page: Page) => page.getByRole("complementary", { name: "Context inspector" });
const graph = (page: Page) => page.getByTestId("case-graph");
const drawer = (page: Page) => page.getByRole("region", { name: "Evidence drawer" });
const accountMark = (page: Page, id: string) => page.getByRole("button", { name: `Account ${id}`, exact: true });
const table = (page: Page) => page.getByRole("table", { name: "Transactions" });

async function openExplorer(page: Page, caseId = "CASE-001") {
  await page.goto(`/explorer?case_id=${caseId}`);
  await expect(graph(page)).toHaveAttribute("data-ready", "true", { timeout: 15_000 });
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

/** Centre of an account's mark, in page pixels. */
async function centre(page: Page, id: string) {
  const box = (await accountMark(page, id).boundingBox())!;
  return { x: Math.round(box.x + box.width / 2), y: Math.round(box.y + box.height / 2) };
}
const clickAccount = async (page: Page, id: string) => {
  const { x, y } = await centre(page, id);
  await page.mouse.click(x, y);
};
/** Clicks a straight transfer a third of the way along, clear of its label. */
const clickTransfer = async (page: Page, from: string, to: string) => {
  const a = await centre(page, from);
  const b = await centre(page, to);
  await page.mouse.click(a.x + (b.x - a.x) * 0.3, a.y + (b.y - a.y) * 0.3);
};
/** What the inspector says about a selection, once its records have loaded. */
const detail = async (page: Page, heading: string) => {
  await expect(inspector(page).getByRole("heading", { name: heading })).toBeVisible();
  await expect(inspector(page).getByText(/^Loading/)).toHaveCount(0);
  return inspector(page).innerText();
};

test("the same ID opens the same thing from the queue, the graph and the table", async ({ page }) => {
  test.slow(); // three page loads, the first one cold
  // A case: Command Center queue, Investigations queue and link.
  await page.goto("/command-center");
  await page.getByRole("button", { name: "Open in Network Explorer" }).first().click();
  await expect(page).toHaveURL(/\/explorer\?case_id=CASE-001$/);
  await expect(drawer(page).getByRole("button")).toHaveCount(4); // EV-001 to EV-003 and the 10:40 run's SYN-EV-201
  const fromCommandCenter = await detail(page, "CASE-001");
  await page.goto("/investigations");
  await page.getByRole("table", { name: "Cases" }).getByRole("row", { name: /^CASE-001/ }).click();
  await expect(page).toHaveURL(/\/investigations\?case_id=CASE-001$/);
  await expect(inspector(page).getByRole("button", { name: /^EV-/ })).toHaveCount(3);
  expect(await detail(page, "CASE-001")).toBe(fromCommandCenter);

  // A transfer: graph, table and evidence.
  await page.getByRole("button", { name: "Open in Network Explorer" }).click();
  await expect(graph(page)).toHaveAttribute("data-ready", "true", { timeout: 15_000 });
  await clickTransfer(page, "D", "E");
  await expect(inspector(page).getByText("AL-006")).toBeVisible();
  const fromGraph = await detail(page, "TX-0012");
  await clickAccount(page, "B");
  await page.getByRole("button", { name: "Table", exact: true }).click();
  await table(page).getByRole("row", { name: /TX-0012/ }).click();
  expect(await detail(page, "TX-0012")).toBe(fromGraph);
  await drawer(page).getByRole("button", { name: /^EV-002/ }).click();
  await inspector(page).getByRole("button", { name: /^TX-0012/ }).click();
  expect(await detail(page, "TX-0012")).toBe(fromGraph);

  // An account: case graph by mouse, case graph by keyboard, overview list.
  await page.getByRole("button", { name: "Graph", exact: true }).click();
  await expect(graph(page)).toHaveAttribute("data-ready", "true");
  await clickAccount(page, "C");
  await expect(inspector(page).getByText("Pass-through")).toBeVisible();
  const byMouse = await detail(page, "Account C");
  await accountMark(page, "B").focus();
  await page.keyboard.press("Enter");
  await detail(page, "Account B");
  await accountMark(page, "C").focus();
  await page.keyboard.press("Enter");
  expect(await detail(page, "Account C")).toBe(byMouse);
  await page.getByRole("link", { name: "Command Center" }).click();
  await page.getByRole("button", { name: "List", exact: true }).click();
  await page.getByRole("table", { name: "Accounts" }).getByRole("row", { name: /^B / }).click();
  await page.getByRole("table", { name: "Accounts" }).getByRole("row", { name: /^C / }).click();
  expect(await detail(page, "Account C")).toBe(byMouse);
});

test("parallel transfers can be picked one by one", async ({ page }) => {
  await patchFixture(page, (s) =>
    s.replace('tx("TX-0008"', 'tx("TX-9001", "B", "C", 500, "10:17"), tx("TX-9002", "B", "C", 90000, "10:18"), tx("TX-9003", "C", "B", 700, "10:19"), tx("TX-0008"'),
  );
  await openExplorer(page);
  const b = await centre(page, "B");
  const c = await centre(page, "C");
  const length = Math.hypot(c.x - b.x, c.y - b.y);
  const [nx, ny] = [-(c.y - b.y) / length, (c.x - b.x) / length];
  const found = new Set<string>();
  // Walk across the bundle, a third of the way from B to C.
  for (let offset = -40; offset <= 40; offset += 4) {
    await page.mouse.click(b.x + (c.x - b.x) * 0.35 + nx * offset, b.y + (c.y - b.y) * 0.35 + ny * offset);
    const heading = inspector(page).getByRole("heading", { name: /^TX-/ });
    if (await heading.count()) found.add(await heading.innerText());
  }
  expect([...found].sort()).toEqual(expect.arrayContaining(["TX-0005", "TX-9001", "TX-9002", "TX-9003"]));
});

test("switching the layout keeps the selection, and the view fits the space it has", async ({ page }) => {
  await openExplorer(page);
  const expectAllInside = () =>
    expect
      .poll(async () => {
        const area = (await graph(page).boundingBox())!;
        const marks = await Promise.all(["A", "B", "C", "D", "E", "F", "M", "Y3"].map((id) => centre(page, id)));
        return marks.every((m) => m.x > area.x && m.y > area.y && m.x < area.x + area.width && m.y < area.y + area.height);
      })
      .toBe(true);
  await expectAllInside();
  await clickTransfer(page, "D", "E");
  await detail(page, "TX-0012");
  const force = await centre(page, "A");
  await page.getByRole("button", { name: "Time order" }).click();
  await expect.poll(() => centre(page, "A")).not.toEqual(force);
  await expectAllInside();
  const order = await Promise.all(["A", "B", "C", "E", "F"].map(async (id) => (await centre(page, id)).x));
  expect(order).toEqual([...order].sort((x, y) => x - y));
  await detail(page, "TX-0012");
  await page.getByRole("button", { name: "Force" }).click();
  await expect.poll(() => centre(page, "A")).toEqual(force); // the same places as before
  await detail(page, "TX-0012");
  await page.getByRole("button", { name: "Filters" }).click(); // takes height from the graph
  await expectAllInside();
  const before = await centre(page, "B");
  await page.getByRole("button", { name: "Zoom in" }).click();
  await expect.poll(() => centre(page, "B")).not.toEqual(before);
  await page.getByRole("button", { name: "Fit graph to view" }).click();
  await expect.poll(() => centre(page, "B")).toEqual(before);
});

test("filters are announced, apply to the table too, and change no record", async ({ page }) => {
  await openExplorer(page);
  await clickAccount(page, "M");
  await expect(inspector(page).getByText("Potential bystander")).toBeVisible();
  const before = await detail(page, "Account M");
  await expect(page.getByText(/^Filtered view/)).toHaveCount(0);
  await page.getByRole("button", { name: "Filters" }).click();
  await page.getByLabel("Minimum score").fill("0.75");
  await expect(page.getByText("Filtered view: 6 of 8 accounts, 6 of 8 transfers")).toBeVisible(); // A has no score, so it stays
  await expect(page.getByText("The selected item is hidden by the filters.")).toBeVisible();
  expect(await detail(page, "Account M")).toBe(before);
  await page.getByLabel("No score supplied").uncheck();
  await expect(page.getByText("Filtered view: 5 of 8 accounts, 5 of 8 transfers")).toBeVisible();
  await page.getByLabel("Minimum amount (INR)").fill("2,36,000");
  await expect(page.getByText("Filtered view: 5 of 8 accounts, 4 of 8 transfers")).toBeVisible();
  await page.getByRole("button", { name: "Table", exact: true }).click();
  await expect(table(page).getByRole("row")).toHaveCount(5); // with the header
  await page.getByLabel("Minimum score").fill("7");
  await expect(page.getByText("Not a valid value, so no limit is set")).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(page.getByText(/^Filtered view/)).toHaveCount(0);
  await expect(table(page).getByRole("row")).toHaveCount(9);
});

test("neighbourhoods expand and collapse from loaded data and say what is missing", async ({ page }) => {
  await openExplorer(page);
  const badge = page.getByText(/^Incomplete: loaded data only/);
  await expect(badge).toHaveText("Incomplete: loaded data only · 2 loaded transfers not shown");
  await expect(accountMark(page, "X6")).toHaveCount(0);
  // G counts a double click only when its second click comes within 200 ms of the first.
  // On an unselected account the first click selects it and redraws the graph, which can
  // take longer on a busy machine. So select M first, and wait until it shows as selected:
  // selecting it again then changes nothing, and both clicks land together.
  await clickAccount(page, "M");
  await expect(accountMark(page, "M")).toHaveAttribute("aria-pressed", "true");
  await detail(page, "Account M");
  const { x, y } = await centre(page, "M");
  await page.mouse.dblclick(x, y);
  await expect(accountMark(page, "X6")).toHaveCount(1);
  await detail(page, "Account M");
  await page.getByRole("button", { name: "Collapse M" }).click();
  await expect(accountMark(page, "X6")).toHaveCount(0);
  await accountMark(page, "Y3").focus();
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Expand Y3" }).click();
  await expect(accountMark(page, "Y2")).toHaveCount(1);
  await expect(badge).toHaveText("Incomplete: loaded data only · 2 loaded transfers not shown"); // M's, and now Y2's
});

test("clicking evidence highlights its transfers and says which are not shown", async ({ page }) => {
  await openExplorer(page);
  await drawer(page).getByRole("button", { name: /^EV-001/ }).click();
  await expect(drawer(page).getByText("Highlighting 3 of 3 transfers.")).toBeVisible();
  await clickAccount(page, "B");
  await page.getByRole("button", { name: "Collapse B" }).click(); // hides A, and with it TX-0003
  await drawer(page).getByRole("button", { name: /^EV-001/ }).click();
  await expect(drawer(page).getByText("Highlighting 2 of 3 transfers. Not on the graph now: TX-0003.")).toBeVisible();
  await page.getByRole("button", { name: "Table", exact: true }).click();
  await expect(table(page).locator(".text-accent-2")).toHaveCount(2);
});

test("path focus says that it is not attribution", async ({ page }) => {
  await openExplorer(page);
  await page.getByRole("button", { name: "Path focus" }).click();
  await expect(page.getByText("Path focus: select an account or a transfer.")).toBeVisible();
  await clickTransfer(page, "C", "E");
  await expect(page.getByText(/It is not AFCE attribution/)).toBeVisible();
  await page.getByRole("button", { name: "Table", exact: true }).click();
  // TX-0011 itself is selected; before it came TX-0003 and TX-0005, after it TX-0015.
  await expect(table(page).locator(".text-accent-2")).toHaveCount(3);
});

test("uses the SVG graph when a canvas is not available", async ({ page }) => {
  await page.addInitScript(() => {
    HTMLCanvasElement.prototype.getContext = (() => null) as typeof HTMLCanvasElement.prototype.getContext;
  });
  await page.goto("/explorer?case_id=CASE-001");
  await expect(page.getByTestId("svg-fallback")).toBeVisible();
  await accountMark(page, "D").click();
  await detail(page, "Account D");
});

test("a long case queue draws only the rows in view", async ({ page }) => {
  await patchFixture(page, (s) =>
    s.replace(
      "export const cases = [",
      'export const cases = [...Array.from({ length: 2000 }, (_, i) => ({ schema_version: V, case_id: `SYN-CASE-${i + 1}`, ring_ids: ["SYN-C2"], evidence_ids: ["EV-004"], status: "open" })),',
    ),
  );
  await page.goto("/investigations");
  const queue = page.getByRole("table", { name: "Cases" });
  await expect(page.getByText("Cases (2002 loaded)")).toBeVisible();
  await expect(queue.getByRole("row", { name: /^SYN-CASE-1 / })).toBeVisible();
  expect(await queue.getByRole("row").count()).toBeLessThan(60);
  await queue.locator(".overflow-auto").evaluate((el) => el.scrollTo(0, el.scrollHeight));
  await queue.getByRole("row", { name: /^CASE-002/ }).click();
  await detail(page, "CASE-002");
});

test("a reviewer decision shows its audit event and never reaches the URL", async ({ page }) => {
  await page.goto("/investigations?case_id=CASE-002");
  await expect(page.getByRole("main").getByText("EV-005 · unresolved reference")).toBeVisible();
  const form = page.getByRole("form", { name: "Reviewer decision" });
  await expect(form.getByText("No account action is taken.")).toBeVisible();
  await form.getByLabel("Reviewer ID").fill("reviewer-demo");
  await form.getByLabel("Approve").check();
  await form.getByRole("button", { name: "Record decision" }).click();
  await expect(form.getByText("feedback:approve")).toBeVisible();
  await expect(form.getByText("Synthetic: nothing was saved")).toBeVisible();
  await expect(page).toHaveURL(/\/investigations\?case_id=CASE-002$/);
});

test("opens on the candidate rings with a key, and hovering an account highlights it with a card", async ({ page }) => {
  await page.goto("/explorer?case_id=CASE-001");
  await expect(page.getByTestId("case-graph")).toHaveAttribute("data-ready", "true", { timeout: 20_000 });
  await expect(page.getByTestId("ring-key").locator('[data-ring="SYN-C1"]')).toContainText("Candidate ring A (suspected)");
  const b = await page.locator('[data-account="B"]').boundingBox();
  await page.mouse.move(b!.x + b!.width / 2, b!.y + b!.height / 2);
  const card = page.getByTestId("graph-hover-card");
  await expect(card).toContainText("B");
  await expect(card).toContainText("Candidate ring A (suspected) · SYN-C1");
  await expect(card).toContainText("Supplied score");
  await expect(card).toHaveCSS("backdrop-filter", /blur/); // translucent
  await page.mouse.move(2, 2);
  await expect(card).toHaveCount(0);
});
