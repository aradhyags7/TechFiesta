import { expect, test, type Page } from "@playwright/test";

/**
 * Live views wired to main's API: Nexus operations and the Lab's AFCE job.
 *
 * Requires the backend on STRATUM_API_URL (default http://127.0.0.1:8000),
 * seeded via `python -m stratum_api.dev_server --seed synthetic`. Every
 * expectation is worked out from what the API answers here, so the views are
 * checked against real responses and never against made-up records.
 */
const NOT_FOUND = "Failed to load resource: the server responded with a status of 404 (Not Found)";

async function live(page: Page, path: string) {
  await page.goto(path, { waitUntil: "domcontentloaded" });
  await page.locator("label").filter({ hasText: "Live API" }).click();
  await expect(page.getByRole("radio", { name: "Live API" })).toBeChecked();
}

test("Nexus says what GET /operations supplied", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));

  const res = await page.request.get("/api/v1/operations");
  expect(res.status()).toBe(200);
  const body = (await res.json()) as { schema_version: string; items: unknown[]; next_cursor: string | null };
  expect(body.schema_version).toBe("1.0.0");
  const n = body.items.length;

  await live(page, "/nexus");
  await expect(page.getByText(n === 0 ? "Operations: none supplied." : new RegExp(`Operations: ${n} supplied`)).first()).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("Synthetic fixture")).toHaveCount(0);
  expect(errors.filter((e) => e !== NOT_FOUND)).toEqual([]);
});

test("the Lab's AFCE job panel lists the API's rings, and the job routes answer as documented", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));

  // The rings the panel can offer: every snapshot's candidate rings, as the API answers them.
  const snaps = (await (await page.request.get("/api/v1/snapshots")).json()) as { items: { snapshot_id: string }[] };
  let rings = 0;
  for (const s of snaps.items) {
    const r = (await (await page.request.get(`/api/v1/rings?snapshot_id=${encodeURIComponent(s.snapshot_id)}`)).json()) as { items: unknown[] };
    rings += r.items.length;
  }

  await live(page, "/lab");
  const panel = page.getByRole("form", { name: "AFCE job" });
  await expect(panel).toBeVisible({ timeout: 15_000 });
  if (rings === 0) {
    await expect(page.getByText("The API supplied no candidate rings, so there is nothing to run AFCE on.")).toBeVisible({ timeout: 15_000 });
    await expect(panel.getByRole("button", { name: "Submit AFCE job" })).toBeDisabled();
  } else {
    await expect(panel.getByLabel("Ring and its snapshot").locator("option")).toHaveCount(rings + 1, { timeout: 15_000 });
  }
  await expect(page.getByText("No AFCE job submitted yet.")).toBeVisible();

  // The routes the panel uses: a job is accepted as queued, then answers one of the documented statuses.
  const runId = `E2E-${Date.now()}`;
  const submit = await page.request.post("/api/v1/analysis/afce", {
    data: { schema_version: "1.0.0", run_id: runId, snapshot_id: "SYN-SNAP-1", ring_id: "SYN-RING-1", seed_transaction_ids: ["SYN-TX-E2E"], max_states: 1, dataset_id: "SYN-DS-1" },
  });
  expect(submit.status()).toBe(202);
  expect(await submit.json()).toMatchObject({ schema_version: "1.0.0", run_id: runId, status: "queued" });
  const status = await page.request.get(`/api/v1/analysis/afce/${runId}`);
  const job = (await status.json()) as { run_id: string; status: string; error?: { code: string; message: string } };
  expect(job.run_id).toBe(runId);
  expect(["queued", "running", "completed", "failed"]).toContain(job.status);
  expect(status.status()).toBe(job.status === "queued" || job.status === "running" ? 202 : 200);
  if (job.status === "failed") expect(job.error?.message).toBeTruthy();
  expect((await page.request.get("/api/v1/analysis/afce/E2E-NO-SUCH-RUN")).status()).toBe(404);

  expect(errors.filter((e) => e !== NOT_FOUND)).toEqual([]);
});
