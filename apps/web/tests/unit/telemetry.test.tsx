/**
 * Telemetry: the browser sampler stops its frame loop, observer and timer when the
 * view closes or the tab hides, and never writes to the replay store.
 * Benchmarks: supplied search metrics per run reached, gaps as Unavailable.
 */
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setSource } from "@/api/client";
import { mockSource } from "@/api/mockSource";
import { Providers } from "@/app/providers";
import { routes } from "@/app/router";
import { CONTEXT_NOTE, ML_NOTE, runsAt } from "@/features/benchmarks/View";
import { ENGINE_NOTE, NOT_SUPPORTED } from "@/features/telemetry/View";
import { SAMPLE_MS, useBrowserTelemetry } from "@/hooks/useBrowserTelemetry";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";

// jsdom has no canvas, so ECharts cannot draw here; the browser suite checks the drawn charts.
vi.mock("echarts/core", async (original) => ({ ...(await original<typeof import("echarts/core")>()), init: () => ({ setOption() {}, resize() {}, dispose() {} }) }));
vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
const real = { raf: globalThis.requestAnimationFrame, caf: globalThis.cancelAnimationFrame, po: globalThis.PerformanceObserver };

describe("useBrowserTelemetry", () => {
  let rafId = 0;
  let hidden = false;
  const raf = vi.fn(() => ++rafId);
  const caf = vi.fn();
  class FakeObserver {
    static supportedEntryTypes = ["longtask"];
    static made: FakeObserver[] = [];
    observe = vi.fn();
    disconnect = vi.fn();
    constructor() {
      FakeObserver.made.push(this);
    }
  }

  function Probe() {
    const t = useBrowserTelemetry();
    return <p data-testid="probe">{`${t.samples.length} ${t.sampling} ${t.longTasks}`}</p>;
  }
  const setHidden = (value: boolean) => {
    hidden = value;
    act(() => void document.dispatchEvent(new Event("visibilitychange")));
  };

  beforeEach(() => {
    rafId = 0;
    hidden = false;
    FakeObserver.made = [];
    raf.mockClear();
    caf.mockClear();
    vi.stubGlobal("requestAnimationFrame", raf);
    vi.stubGlobal("cancelAnimationFrame", caf);
    vi.stubGlobal("PerformanceObserver", FakeObserver);
    Object.defineProperty(document, "hidden", { configurable: true, get: () => hidden });
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    usePlayback.getState().reset();
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.stubGlobal("requestAnimationFrame", real.raf);
    vi.stubGlobal("cancelAnimationFrame", real.caf);
    vi.stubGlobal("PerformanceObserver", real.po);
    Reflect.deleteProperty(document, "hidden");
  });

  it("samples once a second and stops everything when the view closes", () => {
    const replay = usePlayback.getState();
    const view = render(<Probe />);
    expect(raf).toHaveBeenCalledTimes(1);
    expect(FakeObserver.made[0]!.observe).toHaveBeenCalledWith({ type: "longtask" });
    expect(vi.getTimerCount()).toBe(1);
    act(() => void vi.advanceTimersByTime(SAMPLE_MS * 2));
    expect(screen.getByTestId("probe").textContent).toBe("2 true true");

    view.unmount();
    expect(caf).toHaveBeenLastCalledWith(rafId);
    expect(FakeObserver.made[0]!.disconnect).toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
    // Only read, never written.
    expect(usePlayback.getState()).toBe(replay);
  });

  it("stops while the tab is hidden and starts afresh when it shows", () => {
    render(<Probe />);
    setHidden(true);
    expect(caf).toHaveBeenLastCalledWith(rafId);
    expect(FakeObserver.made[0]!.disconnect).toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
    expect(screen.getByTestId("probe").textContent).toBe("0 false true");
    act(() => void vi.advanceTimersByTime(SAMPLE_MS * 3));
    expect(screen.getByTestId("probe").textContent).toBe("0 false true");

    setHidden(false);
    expect(FakeObserver.made).toHaveLength(2);
    expect(vi.getTimerCount()).toBe(1);
    act(() => void vi.advanceTimersByTime(SAMPLE_MS));
    expect(screen.getByTestId("probe").textContent).toBe("1 true true");
  });

  it("does not start while the tab is already hidden", () => {
    hidden = true;
    render(<Probe />);
    expect(raf).not.toHaveBeenCalled();
    expect(FakeObserver.made).toHaveLength(0);
    expect(vi.getTimerCount()).toBe(0);
  });
});

async function openRoute(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<Providers><RouterProvider router={router} /></Providers>);
  return router;
}

describe("Telemetry view", () => {
  beforeEach(() => {
    useInvestigation.getState().reset();
    usePlayback.getState().reset();
  });
  afterEach(cleanup);

  it("says what this browser cannot measure, and that engine telemetry is not supplied", async () => {
    await openRoute("/telemetry");
    expect(await screen.findByText(ENGINE_NOTE)).toBeTruthy();
    // jsdom has neither long tasks nor performance.memory.
    expect(screen.getAllByText(NOT_SUPPORTED)).toHaveLength(2);
    expect(screen.getAllByText("Measured in this browser").length).toBeGreaterThan(0);
    expect(screen.getByText(/Event stream: offline \(fixture\)/)).toBeTruthy();
  });
});

describe("Benchmarks", () => {
  const runs = [
    { runId: "A", snapshotId: "S1", asOf: "2026-01-01T10:00:00Z" },
    { runId: "B", snapshotId: "S2", asOf: "2026-01-01T11:00:00Z" },
  ];

  beforeEach(() => {
    useInvestigation.getState().reset();
    usePlayback.getState().reset();
    setSource(mockSource);
  });
  afterEach(() => {
    cleanup();
    setSource(mockSource);
  });

  it("keeps the runs the replay has reached", () => {
    expect(runsAt(runs, false, null).map((r) => r.runId)).toEqual(["A", "B"]);
    expect(runsAt(runs, true, "2026-01-01T10:30:00Z").map((r) => r.runId)).toEqual(["A"]);
    expect(runsAt(runs, true, null)).toEqual([]);
  });

  it("shows each run's supplied metrics, and what is not supplied", async () => {
    await openRoute("/benchmarks?case_id=CASE-001");
    const table = within(await screen.findByRole("table", { name: "AFCE runs and search metrics" }));
    expect(table.getByText("612")).toBeTruthy();
    expect(table.getByText("1,284")).toBeTruthy();
    expect(table.getAllByText("No")).toHaveLength(2);
    expect(screen.getByRole("img", { name: /^Explored and pruned per run, count\. SYN-R-002: explored 612, pruned 540; R-001: explored 1,284, pruned 1,101/ })).toBeTruthy();
    expect(screen.getByText(ML_NOTE)).toBeTruthy();
    expect(screen.getByText(CONTEXT_NOTE)).toBeTruthy();
  });

  it("marks a run without metrics Unavailable, never zero", async () => {
    // Test-only source: R-001 has no metrics.
    setSource({ ...mockSource, getSearchMetrics: async (id) => (id === "R-001" ? undefined : mockSource.getSearchMetrics(id)) });
    await openRoute("/benchmarks?case_id=CASE-001");
    const table = within(await screen.findByRole("table", { name: "AFCE runs and search metrics" }));
    const row = table.getByText("R-001").closest("tr")!;
    expect(within(row).getAllByText("Unavailable")).toHaveLength(3);
    expect(screen.getByRole("img", { name: /R-001: elapsed_ms Unavailable|R-001: Unavailable/ })).toBeTruthy();
  });

  it("is Unavailable before the replay reaches a run", async () => {
    await openRoute("/benchmarks?case_id=CASE-001");
    await waitFor(() => expect(useInvestigation.getState().caseId).toBe("CASE-001"));
    await screen.findByRole("table", { name: "AFCE runs and search metrics" });
    usePlayback.setState({ status: "paused", asOf: "2026-01-01T10:20:00Z", generation: usePlayback.getState().generation + 1 });
    expect(await screen.findByText("Unavailable: no AFCE run up to 10:20:00 UTC")).toBeTruthy();
    usePlayback.setState({ status: "paused", asOf: "2026-01-01T10:45:00Z", generation: usePlayback.getState().generation + 1 });
    const table = within(await screen.findByRole("table", { name: "AFCE runs and search metrics" }));
    expect(table.queryByText("R-001")).toBeNull();
    expect(table.getByText("SYN-R-002")).toBeTruthy();
  });
});
