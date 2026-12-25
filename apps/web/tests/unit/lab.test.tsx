/** Lab: the form follows simulation/configuration, the lifecycle is a fixture demo, and ground truth stays withheld. */
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import configurationSchema from "../../../../contracts/schemas/v1/simulation/configuration.schema.json";
import { setSource } from "@/api/client";
import type { DataSource } from "@/api/source";
import { mockSource } from "@/api/mockSource";
import { qk } from "@/api/queryKeys";
import { Providers } from "@/app/providers";
import { routes } from "@/app/router";
import { AFCE_LIVE_ONLY } from "@/features/laboratory/AfceJob";
import { FIXTURE_DEMO, REVEAL } from "@/features/laboratory/View";
import * as fx from "@/mocks/fixtures/syntheticDemo";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";
import { detectionOutput } from "@/utils/detectionCapture";
import { checkSimulationForm, SIMULATION_CONFIG_RULES } from "@/utils/simulationConfig";

vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));

let client: QueryClient;
function Probe() {
  client = useQueryClient();
  return null;
}

/** The fixture source, counting the calls that matter here. */
function spySource() {
  const calls = { groundTruth: 0, simulation: 0 };
  const source: DataSource = {
    ...mockSource,
    getGroundTruth: (id) => (calls.groundTruth++, mockSource.getGroundTruth(id)),
    submitSimulation: (c) => (calls.simulation++, mockSource.submitSimulation(c)),
  };
  setSource(source);
  return calls;
}

async function open(path = "/lab?case_id=CASE-001") {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(
    <Providers>
      <Probe />
      <RouterProvider router={router} />
    </Providers>,
  );
  await waitFor(() => expect(useInvestigation.getState().caseId).toBe("CASE-001"));
  await screen.findByRole("form", { name: "Simulation configuration" });
  return router;
}

function request(seed: string, events: string) {
  const form = screen.getByRole("form", { name: "Simulation configuration" });
  fireEvent.change(within(form).getByLabelText("scenario_id"), { target: { value: "SCN-layered-01" } });
  fireEvent.change(within(form).getByLabelText(/^seed/), { target: { value: seed } });
  fireEvent.change(within(form).getByLabelText(/^event_count/), { target: { value: events } });
  fireEvent.click(within(form).getByRole("button", { name: "Request simulation" }));
}

const toggle = () => screen.getByRole("switch", { name: REVEAL }) as HTMLInputElement;
const capture = () => screen.getByRole("button", { name: /^Capture detection output/ });
const truthCached = () => client.getQueryCache().findAll({ queryKey: ["groundTruth"] }).length > 0;

async function captureAndReveal(calls: { groundTruth: number }) {
  fireEvent.click(capture());
  await screen.findByText(/^Captured (at|with)/);
  expect(calls.groundTruth).toBe(0);
  fireEvent.click(toggle());
  return screen.findByRole("region", { name: "Evaluation comparison" });
}

beforeEach(() => {
  useInvestigation.getState().reset();
  usePlayback.getState().reset();
});
afterEach(() => {
  cleanup();
  setSource(mockSource);
});

describe("the simulation form", () => {
  it("checks exactly what simulation/configuration requires", () => {
    const required = configurationSchema.required.filter((k) => k !== "schema_version");
    expect(Object.keys(SIMULATION_CONFIG_RULES).sort()).toEqual(required.sort());
    expect(Object.keys(configurationSchema.properties).filter((k) => k !== "schema_version").sort()).toEqual(required.sort());
    for (const [k, rule] of Object.entries(SIMULATION_CONFIG_RULES)) {
      expect(configurationSchema.properties[k as keyof typeof SIMULATION_CONFIG_RULES]).toEqual(rule);
    }
    expect(configurationSchema.additionalProperties).toBe(false);
  });

  it("sends only a valid configuration, with nothing the contract does not allow", () => {
    expect(checkSimulationForm({ scenario_id: "SCN-layered-01", seed: "7", event_count: "17" })).toEqual({
      ok: true,
      configuration: { schema_version: "1.0.0", scenario_id: "SCN-layered-01", seed: 7, event_count: 17 },
    });
    expect(checkSimulationForm({ scenario_id: "S", seed: "0", event_count: "0" }).ok).toBe(true);
    const bad = checkSimulationForm({ scenario_id: "", seed: "-1", event_count: "1.5" });
    expect(bad).toEqual({
      ok: false,
      errors: { scenario_id: "Required: at least 1 character.", seed: "Must be 0 or more.", event_count: "Must be a whole number." },
    });
    expect(checkSimulationForm({ scenario_id: "S", seed: "", event_count: "99999999999999999999" })).toEqual({
      ok: false,
      errors: { seed: "Required.", event_count: "Too large to send exactly." },
    });
  });
});

describe("captured detection output", () => {
  const runSnapshot = new Map(fx.afceResults.map((r) => [r.run_id, r.snapshot_id]));
  const evidence = fx.evidence;
  const at = (t: string) => `2026-01-01T${t}:00Z`;

  it("holds only what had been reached by the replay time", () => {
    expect(detectionOutput({ asOf: at("10:40"), snapshots: fx.snapshots, rings: fx.candidateRings, evidence, runSnapshot })).toEqual({
      asOf: at("10:40"),
      snapshotId: "S2",
      ringIds: ["SYN-C1", "SYN-C2"],
      transactionIds: ["TX-0003", "TX-0005", "TX-0006", "TX-0011", "TX-0012"],
    });
    expect(detectionOutput({ asOf: at("10:15"), snapshots: fx.snapshots, rings: fx.candidateRings, evidence, runSnapshot })).toEqual({
      asOf: at("10:15"),
      snapshotId: "S1",
      ringIds: [],
      transactionIds: [],
    });
    expect(detectionOutput({ asOf: at("10:00"), snapshots: fx.snapshots, rings: fx.candidateRings, evidence, runSnapshot }).snapshotId).toBeNull();
    const all = detectionOutput({ asOf: null, snapshots: fx.snapshots, rings: fx.candidateRings, evidence, runSnapshot });
    expect(all.snapshotId).toBe("S3");
    expect(all.transactionIds).toContain("TX-0016");
  });
});

describe("Lab", { timeout: 15_000 }, () => {
  it("shows the lifecycle as a fixture demo, and Unavailable for a configuration with no result", async () => {
    const calls = spySource();
    await open();
    expect(screen.getByText(FIXTURE_DEMO)).toBeTruthy();
    // The fixture starts no AFCE job either.
    expect(screen.getByText(AFCE_LIVE_ONLY)).toBeTruthy();
    expect(capture()).toHaveProperty("disabled", true);
    expect(toggle().disabled).toBe(true);

    request("-1", "1.5");
    expect(await screen.findByText("Must be 0 or more.")).toBeTruthy();
    expect(screen.getByText("Must be a whole number.")).toBeTruthy();
    expect(screen.getByLabelText(/^seed/).getAttribute("aria-invalid")).toBe("true");
    expect(calls.simulation).toBe(0);

    request("8", "17");
    const steps = await screen.findByRole("list", { name: "Request steps" });
    await within(steps).findByText(/The fixture has no result for this configuration/);
    expect(within(steps).getByText(/No backend job was started/)).toBeTruthy();
    expect(within(steps).getByText("Unavailable")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Play replay" })).toHaveProperty("disabled", true);
    expect(capture()).toHaveProperty("disabled", true);
  });

  it("reveals ground truth only after a capture and the explicit toggle, side by side with markers and no scores", async () => {
    const calls = spySource();
    await open();
    request("7", "17");
    await screen.findByText(/Synthetic result: scenario/);
    expect(screen.getByRole("button", { name: "Play replay" })).toHaveProperty("disabled", false);
    expect(toggle().disabled).toBe(true);
    expect(calls.groundTruth).toBe(0);

    const comparison = await captureAndReveal(calls);
    expect(calls.groundTruth).toBe(1);
    const rings = within(comparison).getByRole("list", { name: "Rings: ground truth" });
    expect(within(rings).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "SYN-C1also in the other list",
      "SYN-C2also in the other list",
    ]);
    const transfers = within(comparison).getByRole("list", { name: "Transfers: captured detection output" });
    expect(within(transfers).getAllByRole("listitem")[0]!.textContent).toBe("TX-0003also in the other list");
    expect(comparison.textContent).not.toMatch(/precision:|recall:|%|\d\.\d\d/i);

    fireEvent.click(capture());
    await waitFor(() => expect(toggle().checked).toBe(false));
    expect(screen.queryByRole("region", { name: "Evaluation comparison" })).toBeNull();
    expect(truthCached()).toBe(false);
  });

  it("captures at the replay time, so a capture at 10:40 has only the 10:40 output", async () => {
    spySource();
    await open();
    request("7", "17");
    await screen.findByText(/Synthetic result: scenario/);
    fireEvent.click(screen.getByRole("button", { name: /^S2 / }));
    await waitFor(() => expect(usePlayback.getState().asOf).toBe("2026-01-01T10:40:00Z"));
    fireEvent.click(capture());
    expect(await screen.findByText("Captured at replay time 10:40:00 UTC (snapshot S2).")).toBeTruthy();
    expect(screen.getByRole("region", { name: "Captured detection output" }).textContent).not.toContain("TX-0015");
  });

  it("hides the ground truth when the case changes", async () => {
    const calls = spySource();
    await open();
    request("7", "17");
    await screen.findByText(/Synthetic result: scenario/);
    await captureAndReveal(calls);
    act(() => useInvestigation.getState().openCase({ caseId: "CASE-002", ringId: "SYN-C2" }));
    await waitFor(() => expect(toggle().checked).toBe(false));
    expect(screen.queryByRole("region", { name: "Evaluation comparison" })).toBeNull();
    await waitFor(() => expect(truthCached()).toBe(false));
  });

  it("hides the ground truth and drops the capture when the dataset changes", async () => {
    const calls = spySource();
    await open();
    request("7", "17");
    await screen.findByText(/Synthetic result: scenario/);
    await captureAndReveal(calls);
    act(() => client.setQueryData(qk.scenario(), { ...fx.scenario, dataset_id: "synthetic-other" }));
    await waitFor(() => expect(toggle().checked).toBe(false));
    expect(screen.queryByRole("region", { name: "Evaluation comparison" })).toBeNull();
    expect(screen.getByText("Nothing captured yet.")).toBeTruthy();
    expect(screen.getByText(/which is not the one loaded \(synthetic-other\)/)).toBeTruthy();
    expect(toggle().disabled).toBe(true);
    await waitFor(() => expect(truthCached()).toBe(false));
  });

  it("hides the ground truth when you leave the Lab", async () => {
    const calls = spySource();
    const router = await open();
    request("7", "17");
    await screen.findByText(/Synthetic result: scenario/);
    await captureAndReveal(calls);
    await act(() => router.navigate("/explorer?case_id=CASE-001"));
    await waitFor(() => expect(truthCached()).toBe(false));
    await act(() => router.navigate("/lab?case_id=CASE-001"));
    expect(toggle().checked).toBe(false);
    expect(toggle().disabled).toBe(true);
    expect(screen.queryByRole("region", { name: "Evaluation comparison" })).toBeNull();
    expect(calls.groundTruth).toBe(1);
  });
});

describe("withheld ground truth", () => {
  it("is used by no module but the data layer and the Lab", () => {
    const files = import.meta.glob("/src/**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
    const allowed = new Set([
      "/src/api/source.ts",
      "/src/api/mockSource.ts",
      // Live source: answers "not served" without calling the API.
      "/src/api/httpSource.ts",
      "/src/api/queryKeys.ts",
      "/src/api/queries/index.ts",
      "/src/api/generated/contracts.ts",
      "/src/mocks/fixtures/syntheticDemo.ts",
      "/src/features/laboratory/View.tsx",
    ]);
    const users = Object.entries(files)
      .filter(([, text]) => /groundTruth|GroundTruth/.test(text))
      .map(([path]) => path);
    expect(users.length).toBeGreaterThan(3);
    expect(users.filter((p) => !allowed.has(p))).toEqual([]);
  });

  it("is never loaded by the detection views", async () => {
    const calls = spySource();
    for (const path of ["/explorer", "/chronos", "/prism", "/aegis", "/spectra", "/afce", "/command-center"]) {
      const router = createMemoryRouter(routes, { initialEntries: [`${path}?case_id=CASE-001`] });
      render(<Providers><RouterProvider router={router} /></Providers>);
      await waitFor(() => expect(useInvestigation.getState().caseId).toBe("CASE-001"));
      await new Promise((r) => setTimeout(r, 300));
      cleanup();
      useInvestigation.getState().reset();
    }
    expect(calls.groundTruth).toBe(0);
  }, 30_000);
});
