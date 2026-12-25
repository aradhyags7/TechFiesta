/** Lab · AFCE job: the form follows engine/afce-request, and every status, error and result is shown as the API gave it. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import afceRequestSchema from "../../../../contracts/schemas/v1/engine/afce-request.schema.json";
import { setSource } from "@/api/client";
import type { BackendAfceJobStatus, BackendAfceRequest } from "@/api/backendContracts";
import type { AfceResult } from "@/api/generated/contracts";
import { ApiProblem, Unavailable } from "@/api/http";
import { mockSource } from "@/api/mockSource";
import type { DataSource } from "@/api/source";
import { Providers } from "@/app/providers";
import { AFCE_LIVE_ONLY, AfceJobPanel, RUN_ID_NOTE } from "@/features/laboratory/AfceJob";
import { candidateRings, transactions } from "@/mocks/fixtures/syntheticDemo";
import { AFCE_REQUEST_RULES, checkAfceJobForm, newRunId, ringKey, seedCandidates } from "@/utils/afceJobForm";

const ring = candidateRings[0]!;
const seeds = seedCandidates(ring, transactions);

afterEach(() => {
  cleanup();
  setSource(mockSource);
});

describe("the AFCE job form", () => {
  it("checks exactly what engine/afce-request requires", () => {
    const required = afceRequestSchema.required.filter((k) => k !== "schema_version");
    expect(Object.keys(AFCE_REQUEST_RULES).sort()).toEqual([...required].sort());
    for (const [k, rule] of Object.entries(AFCE_REQUEST_RULES)) {
      const prop = afceRequestSchema.properties[k as keyof typeof afceRequestSchema.properties] as Record<string, unknown>;
      for (const [name, value] of Object.entries(rule)) expect(prop[name]).toEqual(value);
    }
  });

  it("offers only loaded transfers that touch the ring's accounts, oldest first", () => {
    const accounts = new Set(ring.account_ids);
    expect(seeds.length).toBeGreaterThan(0);
    expect(seeds.every((t) => accounts.has(t.source_account_id) || accounts.has(t.destination_account_id))).toBe(true);
    expect(seeds.map((t) => t.timestamp)).toEqual([...seeds.map((t) => t.timestamp)].sort());
    expect(seedCandidates({ account_ids: ["NOBODY"] }, transactions)).toEqual([]);
  });

  it("names every problem and sends nothing until the form is valid", () => {
    expect(checkAfceJobForm({ ring: "", seeds: [], maxStates: "" }, candidateRings, transactions, "LAB-1")).toEqual({
      ok: false,
      errors: { ring: "Pick a ring.", maxStates: "Required." },
    });
    const key = ringKey(ring);
    expect(checkAfceJobForm({ ring: key, seeds: [], maxStates: "0" }, candidateRings, transactions, "LAB-1")).toEqual({
      ok: false,
      errors: { seeds: "Pick at least one transfer.", maxStates: "Must be 1 or more." },
    });
    expect(checkAfceJobForm({ ring: key, seeds: ["NOT-LOADED"], maxStates: "1.5" }, candidateRings, transactions, "LAB-1")).toEqual({
      ok: false,
      errors: { seeds: "Pick only this ring's loaded transfers.", maxStates: "Must be a whole number." },
    });
    const twoDatasets = [{ ...seeds[0]!, dataset_id: "TEST-DS-A" }, { ...seeds[1]!, dataset_id: "TEST-DS-B" }];
    expect(checkAfceJobForm({ ring: key, seeds: twoDatasets.map((t) => t.transaction_id), maxStates: "5" }, candidateRings, twoDatasets, "LAB-1")).toEqual({
      ok: false,
      errors: { seeds: "The picked transfers name 2 datasets (TEST-DS-A, TEST-DS-B). Pick transfers from one." },
    });
  });

  it("builds the request from the picked ring, its snapshot and the picked transfers' dataset", () => {
    const picked = [seeds[1]!.transaction_id, seeds[0]!.transaction_id, seeds[0]!.transaction_id];
    expect(checkAfceJobForm({ ring: ringKey(ring), seeds: picked, maxStates: " 25 " }, candidateRings, transactions, "LAB-1")).toEqual({
      ok: true,
      request: {
        schema_version: "1.0.0",
        run_id: "LAB-1",
        snapshot_id: ring.snapshot_id,
        ring_id: ring.ring_id,
        seed_transaction_ids: [seeds[1]!.transaction_id, seeds[0]!.transaction_id],
        max_states: 25,
        dataset_id: seeds[0]!.dataset_id,
      },
    });
  });

  it("makes a new run ID each time", () => {
    const a = newRunId();
    expect(a).toMatch(/^LAB-[0-9a-f-]{32,36}$/);
    expect(newRunId()).not.toBe(a);
  });
});

/** A live source that answers only what the panel asks, from fixture rings and transfers. */
function liveSource(over: Partial<DataSource>) {
  const submitted: BackendAfceRequest[] = [];
  const source: DataSource = {
    ...mockSource,
    mode: "live",
    label: "Test live source",
    listCandidateRings: () => Promise.resolve(candidateRings),
    listTransactions: () => Promise.resolve(transactions),
    submitAfceJob: (req) => {
      submitted.push(req);
      return Promise.resolve({ schema_version: "1.0.0", run_id: req.run_id, status: "queued" });
    },
    ...over,
  };
  setSource(source);
  return submitted;
}

async function fillAndSubmit() {
  const form = await screen.findByRole("form", { name: "AFCE job" });
  fireEvent.change(await within(form).findByLabelText("Ring and its snapshot"), { target: { value: ringKey(ring) } });
  fireEvent.click(await within(form).findByRole("checkbox", { name: new RegExp(`^${seeds[0]!.transaction_id}`) }));
  fireEvent.change(within(form).getByLabelText(/^max_states/), { target: { value: "10" } });
  fireEvent.click(within(form).getByRole("button", { name: "Submit AFCE job" }));
}

const status = () => within(screen.getByRole("region", { name: "AFCE job status" }));

describe("the AFCE job panel", { timeout: 15_000 }, () => {
  it("starts no job in fixture mode and says why", () => {
    render(<Providers><AfceJobPanel /></Providers>);
    expect(screen.getByText(AFCE_LIVE_ONLY)).toBeTruthy();
    expect(screen.queryByRole("form", { name: "AFCE job" })).toBeNull();
  });

  it("checks the form before sending, and sends only a valid request", async () => {
    const submitted = liveSource({});
    render(<Providers><AfceJobPanel /></Providers>);
    const form = await screen.findByRole("form", { name: "AFCE job" });
    await within(form).findByLabelText("Ring and its snapshot");
    expect(within(form).getByText(RUN_ID_NOTE)).toBeTruthy();
    fireEvent.click(within(form).getByRole("button", { name: "Submit AFCE job" }));
    expect(await within(form).findByText("Pick a ring.")).toBeTruthy();
    expect(within(form).getByText("Required.")).toBeTruthy();
    expect(submitted).toEqual([]);
  });

  it("follows a job from queued to failed, showing the API's error as sent", async () => {
    const answers: BackendAfceJobStatus["status"][] = ["running", "failed"];
    const getAfceJob = vi.fn(
      (runId: string): Promise<BackendAfceJobStatus> => {
        const s = answers.shift() ?? "failed";
        return Promise.resolve(
          s === "failed"
            ? { schema_version: "1.0.0", run_id: runId, status: s, error: { schema_version: "1.0.0", code: "analysis_failed", message: "runner failed: no runner", request_id: "req-1" } }
            : { schema_version: "1.0.0", run_id: runId, status: s },
        );
      },
    );
    const submitted = liveSource({ getAfceJob });
    render(<Providers><AfceJobPanel /></Providers>);
    await fillAndSubmit();
    await waitFor(() => expect(submitted).toHaveLength(1));
    expect(submitted[0]).toMatchObject({ ring_id: ring.ring_id, snapshot_id: ring.snapshot_id, seed_transaction_ids: [seeds[0]!.transaction_id], max_states: 10 });
    expect(status().getByText(new RegExp(submitted[0]!.run_id))).toBeTruthy();
    expect(await status().findByText("running")).toBeTruthy();
    expect(status().getByText(/Asking again every 2 s/)).toBeTruthy();
    expect(await status().findByText("failed", {}, { timeout: 5_000 })).toBeTruthy();
    expect(status().getByText(/runner failed: no runner/)).toBeTruthy();
    const calls = getAfceJob.mock.calls.length;
    await new Promise((r) => setTimeout(r, 2_500));
    expect(getAfceJob.mock.calls.length).toBe(calls);
    // The next job gets a new run ID.
    expect(screen.getByRole("form", { name: "AFCE job" }).textContent).not.toContain(submitted[0]!.run_id);
  });

  it("shows a completed run's result as supplied", async () => {
    const result = (run_id: string): AfceResult => ({ schema_version: "1.0.0", run_id, snapshot_id: ring.snapshot_id, allocation_ids: ["TEST-AL1", "TEST-AL2"], evidence_ids: ["EV-001"], budget_exhausted: true });
    liveSource({
      getAfceJob: (runId) => Promise.resolve({ schema_version: "1.0.0", run_id: runId, status: "completed" }),
      getAfceResult: (runId) => Promise.resolve(result(runId)),
    });
    render(<Providers><AfceJobPanel /></Providers>);
    await fillAndSubmit();
    expect(await status().findByText("completed")).toBeTruthy();
    const dl = within(await status().findByLabelText(/^AFCE result for LAB-/));
    expect(dl.getByText("2 listed")).toBeTruthy();
    expect(dl.getByText("EV-001")).toBeTruthy();
    expect(dl.getByText("yes (as supplied)")).toBeTruthy();
  });

  it("shows a refused job, a missing run and an unreadable status as they are", async () => {
    liveSource({ submitAfceJob: () => Promise.reject(new ApiProblem(400, "invalid_request", "'max_states' must be an integer >= 1", "req-1", null)) });
    render(<Providers><AfceJobPanel /></Providers>);
    await fillAndSubmit();
    expect(await status().findByText("The API did not take the job: HTTP 400 · invalid_request · 'max_states' must be an integer >= 1")).toBeTruthy();
    cleanup();

    liveSource({ getAfceJob: () => Promise.resolve(undefined) });
    render(<Providers><AfceJobPanel /></Providers>);
    await fillAndSubmit();
    expect(await status().findByText(/^The API has no run LAB-/)).toBeTruthy();
    cleanup();

    liveSource({ getAfceJob: () => Promise.reject(new Unavailable("AFCE job", "the response invalid status (outside the v1 contract, H-018)")) });
    render(<Providers><AfceJobPanel /></Providers>);
    await fillAndSubmit();
    expect(await status().findByText(/Status: Unavailable: the response invalid status/)).toBeTruthy();
    expect(status().getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("says when the API supplies no ring, or the ring has no loaded transfer", async () => {
    liveSource({ listCandidateRings: () => Promise.resolve([]) });
    render(<Providers><AfceJobPanel /></Providers>);
    expect(await screen.findByText("The API supplied no candidate rings, so there is nothing to run AFCE on.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Submit AFCE job" })).toHaveProperty("disabled", true);
    cleanup();

    liveSource({ listTransactions: () => Promise.resolve([]) });
    render(<Providers><AfceJobPanel /></Providers>);
    fireEvent.change(await screen.findByLabelText("Ring and its snapshot"), { target: { value: ringKey(ring) } });
    expect(await screen.findByText("No loaded transfer touches this ring's accounts, so none can seed a run.")).toBeTruthy();
  });
});
