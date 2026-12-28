/**
 * Live API mode in a real browser, on MOCKED routes (page.route). Bodies follow
 * the shapes origin/backend f315b10 returns; no backend runs here. Every
 * /api/v1 request is answered by the mock, so nothing reaches the dev proxy.
 */
import { expect, test, type Page, type Route } from "@playwright/test";

const page1 = (items: unknown[]) => ({ schema_version: "1.0.0", items, next_cursor: null });
const caseRow = { schema_version: "1.0.0", case_id: "SYN-CASE-1", ring_ids: ["SYN-RING-1"], evidence_ids: ["SYN-EV-1"], status: "open", run_id: "SYN-RUN-2" };
const snapshotRow = { dataset_id: "SYN-DS-1", snapshot_id: "SYN-SNAP-1", as_of: "2026-01-01T10:00:00Z", currency: "INR" };
const runRow = { schema_version: "1.0.0", run_id: "SYN-RUN-2", dataset_id: "SYN-DS-1", snapshot_id: "SYN-SNAP-1", case_id: "SYN-CASE-1", currency: "INR" };
const apiError = (code: string, message: string) => ({ schema_version: "1.0.0", code, message });

const tx = (id: string, at: string) => ({
  schema_version: "1.0.0",
  transaction_id: `SYN-TX-${id}`,
  source_account_id: "SYN-ACC-1",
  destination_account_id: "SYN-ACC-2",
  amount_minor: 10000,
  currency: "INR",
  timestamp: at,
  dataset_id: "SYN-DS-1",
});
const frame = (id: string, at: string, generation = 1) => {
  const env = { schema_version: "1.0.0", event_id: id, event_type: "transactions.ingested", generation, subject: id, occurred_at: at, run_id: "SYN-RUN-2", payload: tx(id, at) };
  return `id: ${id}\nevent: transactions.ingested\ndata: ${JSON.stringify(env)}\n\n`;
};
const json = (route: Route, body: unknown, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

interface Mock {
  events: (lastEventId: string | null, n: number) => { status: number; body: string; contentType: string };
  /** true: 401 everywhere. "after-run": the run is accepted, then every other route answers 401. */
  noAuth?: boolean | "after-run";
  /** The /snapshots items; default: the backend's rows, which lack schema_version and graph_id. */
  snapshots?: () => unknown[];
  /** Counts /snapshots requests. */
  onSnapshots?: () => void;
  /** The /events/generations items; default: generation 1. */
  generations?: () => unknown[];
}

/** Answers every /api/v1 route as the backend does. Records event requests. */
async function mockApi(page: Page, mock: Mock) {
  const eventRequests: (string | null)[] = [];
  await page.route("**/api/v1/**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    const startsRun = path === "/api/v1/runs" && route.request().method() === "POST";
    if (mock.noAuth === true || (mock.noAuth === "after-run" && !startsRun)) return json(route, apiError("unauthorized", "Missing authenticated reviewer context"), 401);
    if (path === "/api/v1/events") {
      const last = (await route.request().headerValue("last-event-id")) ?? null;
      eventRequests.push(last);
      const r = mock.events(last, eventRequests.length);
      return route.fulfill({ status: r.status, contentType: r.contentType, body: r.body });
    }
    // "Run live demo" starts a run, asks for its status, and opens the stream (f9a8155).
    if (startsRun) return json(route, { ...runRow, status: "queued", request_id: "SYN-REQ-1" }, 202);
    if (path === "/api/v1/runs/SYN-RUN-2") return json(route, { ...runRow, status: "running", created_at: "2026-01-01T10:00:00Z" });
    if (path === "/api/v1/cases") return json(route, page1([caseRow]));
    if (path === "/api/v1/cases/SYN-CASE-1") return json(route, caseRow);
    if (path === "/api/v1/evidence") return json(route, page1([]));
    if (path === "/api/v1/snapshots") {
      mock.onSnapshots?.();
      return json(route, page1(mock.snapshots?.() ?? [snapshotRow]));
    }
    if (path === "/api/v1/rings") return json(route, page1([]));
    if (path === "/api/v1/events/generations") {
      return json(route, page1(mock.generations?.() ?? [{ generation: 1, run_id: "SYN-RUN-2", created_at: "2026-01-01T10:00:00Z" }]));
    }
    // Served since d2536bb: one bounded page for the newest snapshot's dataset.
    if (path === "/api/v1/transactions") {
      if (url.searchParams.get("dataset_id") !== "SYN-DS-1") return json(route, apiError("invalid_request", "Missing required query parameter 'dataset_id'"), 400);
      return json(route, page1([tx("t1", "2026-01-01T09:00:00Z")]));
    }
    return json(route, apiError("not_found", `Route '${path}' not found`), 404);
  });
  return eventRequests;
}

const sse = (body: string) => ({ status: 200, contentType: "text/event-stream; charset=utf-8", body });

async function goLive(page: Page, generation: number | null) {
  await page.goto("/command-center");
  await page.getByRole("group", { name: "Data source" }).waitFor({ timeout: 15_000 });
  await expect(page.getByRole("radio", { name: "Fixture" })).toBeChecked();
  // Pins the generation as VITE_STRATUM_REPLAY_GENERATION would; null asks GET /events/generations.
  await page.evaluate(async (g) => {
    const path = "/src/api/liveConfig.ts";
    const { liveConfig } = await import(/* @vite-ignore */ path);
    liveConfig.serverGeneration = g;
  }, generation);
  await page.getByText("Live API", { exact: true }).click();
  await expect(page.getByRole("radio", { name: "Live API" })).toBeChecked();
}

const footer = (page: Page) => page.getByRole("contentinfo", { name: "Playback controls" });
const play = (page: Page) => footer(page).getByRole("button", { name: "Run live demo", exact: true }).click();

test("fixture is the default; live mode shows live records and no fixture records", async ({ page }) => {
  await mockApi(page, { events: () => sse("") });
  await goLive(page, 1);
  await expect(page.getByText("Synthetic fixture")).toHaveCount(0);
  await expect(page.getByText("SYN-CASE-1")).toBeVisible();
  // The one live transfer (two accounts), not the fixture's network.
  await expect(page.getByText("2 accounts · 1 tx (loaded)")).toBeVisible({ timeout: 10_000 });
  await expect(page.getByText("CASE-001")).toHaveCount(0);
  await expect(footer(page).getByText("Speed and seek: Unavailable in live mode (no seek route yet, H-018)")).toBeVisible();
});

test("streams events, drops duplicates, and resumes with Last-Event-ID", async ({ page }) => {
  const requests = await mockApi(page, {
    events: (last) =>
      last === null
        ? sse(": keepalive\n\n" + frame("e1", "2026-01-01T11:00:00Z") + frame("e2", "2026-01-01T11:01:00Z") + frame("e2", "2026-01-01T11:01:00Z"))
        : sse(frame("e3", "2026-01-01T11:02:00Z")),
  });
  await goLive(page, 1);
  await play(page);
  // The stream ends after e2; the driver reconnects and resumes after it.
  await expect(footer(page).getByText("events: 3")).toBeVisible({ timeout: 10_000 });
  expect(requests.slice(0, 2)).toEqual([null, "e2"]);
  await expect(footer(page).getByText("11:02:00 UTC")).toBeVisible();
});

test("a cursor the server no longer knows starts a new generation from the beginning", async ({ page }) => {
  const requests = await mockApi(page, {
    events: (last, n) =>
      last === "e1" ? { status: 400, contentType: "application/json", body: JSON.stringify(apiError("invalid_request", "Unknown Last-Event-ID 'e1' for generation 1")) } : n === 1 ? sse(frame("e1", "2026-01-01T11:00:00Z")) : sse(""),
  });
  await goLive(page, 1);
  const gen = Number((await footer(page).getByText(/^gen: \d+$/).textContent())!.replace("gen: ", ""));
  await play(page);
  await expect(footer(page).getByText(`gen: ${gen + 1}`)).toBeVisible({ timeout: 10_000 });
  expect(requests.slice(0, 3)).toEqual([null, "e1", null]);
});

test("a 401 stops the stream and shows the server's error", async ({ page }) => {
  await mockApi(page, { events: () => sse(""), noAuth: "after-run" });
  await goLive(page, 1);
  await play(page);
  await expect(page.getByText("Event stream disconnected.")).toBeVisible();
  await expect(page.getByText("HTTP 401 · unauthorized · Missing authenticated reviewer context (error body missing request_id)").first()).toBeVisible();
  await expect(page.locator("header").first().getByText("disconnected")).toBeVisible();
});

test("a 401 on the run itself shows the server's error and opens no stream", async ({ page }) => {
  const requests = await mockApi(page, { events: () => sse(""), noAuth: true });
  await goLive(page, 1);
  await play(page);
  await expect(footer(page).getByText(/^Live run error: HTTP 401 · unauthorized · Missing authenticated reviewer context/)).toBeVisible();
  expect(requests).toEqual([]);
});

test("an unusable /snapshots answer offers Try again, which asks once more", async ({ page }) => {
  let usable = false;
  let asked = 0;
  await mockApi(page, {
    events: () => sse(""),
    onSnapshots: () => asked++,
    snapshots: () => [usable ? { ...snapshotRow, schema_version: "1.0.0", graph_id: "SYN-GRAPH-1" } : snapshotRow],
  });
  await goLive(page, 1);
  await page.getByRole("button", { name: "Open in Network Explorer" }).first().click();
  const inspector = page.getByRole("complementary", { name: "Context inspector" });
  const retry = inspector.getByRole("button", { name: "Try again: snapshots" });
  await expect(retry).toBeVisible({ timeout: 10_000 });
  await expect(inspector.getByText("Unavailable", { exact: true }).first()).toBeVisible();
  expect(asked).toBe(1);
  usable = true;
  await retry.click();
  await expect(retry).toHaveCount(0);
  expect(asked).toBe(2);
});

test("without a configured generation the stream asks the server, and opens nothing when it lists none", async ({ page }) => {
  const requests = await mockApi(page, { events: () => sse(""), generations: () => [] });
  await goLive(page, null);
  await play(page);
  await expect(page.getByText("No server generations available to replay.").first()).toBeVisible({ timeout: 10_000 });
  expect(requests).toEqual([]);
});

test("without a configured generation the stream replays the newest one the server lists", async ({ page }) => {
  const requests = await mockApi(page, {
    events: () => sse(frame("e1", "2026-01-01T11:00:00Z", 3)),
    generations: () => [1, 3, 2].map((generation) => ({ generation, run_id: "SYN-RUN-2", created_at: "2026-01-01T10:00:00Z" })),
  });
  await goLive(page, null);
  await play(page);
  await expect(footer(page).getByText("events: 1")).toBeVisible({ timeout: 10_000 });
  expect(requests[0]).toBeNull();
});

test.describe("at 1920x1080", () => {
  test.use({ viewport: { width: 1920, height: 1080 } });
  test("the data source switch sits in the top bar without overlap", async ({ page }) => {
    await mockApi(page, { events: () => sse("") });
    await goLive(page, 1);
    const sw = (await page.getByRole("group", { name: "Data source" }).boundingBox())!;
    const right = (await page.locator("header").first().getByText("case:").boundingBox())!;
    expect(sw.y).toBeLessThan(48);
    expect(sw.x + sw.width).toBeLessThan(right.x);
  });
});
