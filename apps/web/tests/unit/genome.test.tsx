/** Genome: fingerprints reached at the cursor, unlabelled positions, zero on the axis, stable colours, supplied leads only. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Fingerprint, Snapshot } from "@/api/generated/contracts";
import { Providers } from "@/app/providers";
import { routes } from "@/app/router";
import { SIMILARITY_NOTE } from "@/features/genome/View";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";
import { assignSlot, featureLabels, fingerprintsAt, notComparable, zeroDomain } from "@/utils/fingerprints";
import { AlignedBars } from "@/visualization/charts/AlignedBars";

vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));

const V = "1.0.0";
const snaps: Snapshot[] = [
  { schema_version: V, snapshot_id: "T1", as_of: "2026-01-01T10:00:00Z" } as Snapshot,
  { schema_version: V, snapshot_id: "T2", as_of: "2026-01-01T11:00:00Z" } as Snapshot,
];
const fp = (ring: string, snap: string, vector: number[], desc = "d0"): Fingerprint => ({ schema_version: V, ring_id: ring, snapshot_id: snap, descriptor_version: desc, vector });

describe("fingerprint helpers", () => {
  it("picks each ring's newest fingerprint the replay has reached", () => {
    const all = [fp("R1", "T1", [1]), fp("R1", "T2", [2]), fp("R2", "T2", [3])];
    expect(fingerprintsAt(all, snaps, { status: "idle", asOf: null }).map((f) => f.vector[0])).toEqual([2, 3]);
    expect(fingerprintsAt(all, snaps, { status: "paused", asOf: "2026-01-01T10:30:00Z" }).map((f) => f.vector[0])).toEqual([1]);
    expect(fingerprintsAt(all, snaps, { status: "playing", asOf: null })).toEqual([]);
  });

  it("never guesses which record is newest when snapshot times are unknown", () => {
    expect(fingerprintsAt([fp("R1", "X1", [1])], snaps, { status: "idle", asOf: null })).toHaveLength(1);
    expect(fingerprintsAt([fp("R1", "X1", [1]), fp("R1", "X2", [2])], snaps, { status: "idle", asOf: null })).toEqual([]);
    expect(fingerprintsAt([fp("R1", "X1", [1])], snaps, { status: "paused", asOf: "2026-01-01T12:00:00Z" })).toEqual([]);
  });

  it("labels positions only, and compares only the same descriptor and length", () => {
    expect(featureLabels(3)).toEqual(["feature 1 (unlabelled)", "feature 2 (unlabelled)", "feature 3 (unlabelled)"]);
    expect(notComparable(fp("A", "T1", [1, 2]), fp("B", "T1", [3, 4]))).toBeNull();
    expect(notComparable(fp("A", "T1", [1, 2]), fp("B", "T1", [3, 4], "d1"))).toBe("descriptor d1, not d0");
    expect(notComparable(fp("A", "T1", [1, 2]), fp("B", "T1", [3]))).toBe("1 features, not 2");
  });

  it("keeps zero on the axis, negative values included", () => {
    expect(zeroDomain([0.2, 0.9])).toEqual([0, 0.9]);
    expect(zeroDomain([-0.5, 0.3])).toEqual([-0.5, 0.3]);
    expect(zeroDomain([-2, -1])).toEqual([-2, 0]);
    expect(zeroDomain([])).toEqual([0, 1]);
  });

  it("gives colours by ring, so unpicking one never repaints the rest", () => {
    const s = assignSlot(assignSlot({}, "A")!, "B")!;
    expect(s).toEqual({ A: 0, B: 1 });
    const { A: _a, ...withoutA } = s;
    expect(assignSlot(withoutA, "C")).toEqual({ B: 1, C: 0 });
    expect(assignSlot({ A: 0, B: 1, C: 2, D: 3 }, "E")).toBeNull();
  });
});

describe("AlignedBars", () => {
  afterEach(cleanup);
  it("draws negative values left of zero and lists every value in its table", () => {
    render(<AlignedBars label="Test bars" labels={featureLabels(2)} series={[{ id: "R1", color: "#338ced", values: [-0.4, 0.6] }]} />);
    const svg = screen.getByRole("img", { name: /^Test bars\. 2 positions for R1/ });
    const zero = [...svg.querySelectorAll("line")].find((l) => l.getAttribute("stroke") === "#8b9ab3")!;
    const x0 = Number(zero.getAttribute("x1"));
    const ends = [...svg.querySelectorAll("path")].map((p) => Number(/H(-?[\d.]+)/.exec(p.getAttribute("d")!)![1]));
    expect(ends[0]).toBeLessThan(x0);
    expect(ends[1]).toBeGreaterThan(x0);
    fireEvent.click(screen.getByText("Show as table"));
    const details = screen.getByText("Show as table").closest("details")!;
    details.open = true;
    fireEvent(details, new Event("toggle"));
    const table = within(screen.getByRole("table", { name: "Test bars" }));
    expect(table.getByText("-0.4")).toBeTruthy();
    expect(table.getByText("feature 2 (unlabelled)")).toBeTruthy();
  });
});

describe("Genome view", () => {
  async function open(path = "/genome?case_id=CASE-001") {
    const router = createMemoryRouter(routes, { initialEntries: [path] });
    render(<Providers><RouterProvider router={router} /></Providers>);
    await waitFor(() => expect(useInvestigation.getState().caseId).toBe("CASE-001"));
    return router;
  }

  beforeEach(() => {
    useInvestigation.getState().reset();
    usePlayback.getState().reset();
  });
  afterEach(cleanup);

  it("compares the supplied vectors with the open case's ring first, and lists the supplied lead", async () => {
    await open();
    const chart = await screen.findByRole("img", { name: /^Descriptor values, fixture-desc-0\. 5 positions for SYN-C1, SYN-C2/ });
    expect(chart).toBeTruthy();
    expect(screen.getAllByText("feature 1 (unlabelled)").length).toBeGreaterThan(0);
    expect(screen.getByText(SIMILARITY_NOTE)).toBeTruthy();
    expect(await screen.findByText("SYN-C1 → SYN-C2")).toBeTruthy();
    expect(screen.getByText("none supplied")).toBeTruthy();
    // Only the similarity link is a lead here; the observed transfer belongs to Nexus.
    expect(screen.queryByText("SYN-C2 → SYN-C1")).toBeNull();
  });

  it("drops a ring from the bars when unpicked", async () => {
    await open();
    await screen.findByRole("img", { name: /SYN-C1, SYN-C2/ });
    fireEvent.click(screen.getByRole("checkbox", { name: "Compare SYN-C2" }));
    expect(screen.getByRole("img", { name: /^Descriptor values, fixture-desc-0\. 5 positions for SYN-C1\./ })).toBeTruthy();
  });

  it("is Unavailable before the replay reaches a fingerprint", async () => {
    await open();
    usePlayback.setState({ status: "paused", asOf: "2026-01-01T10:40:00Z", generation: usePlayback.getState().generation + 1 });
    expect(await screen.findByText("Unavailable: no fingerprint up to 10:40:00 UTC")).toBeTruthy();
  });

  it("opens a ring's case in Network Explorer", async () => {
    const router = await open();
    fireEvent.click(await screen.findByRole("button", { name: "Open CASE-002 in Network Explorer" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/explorer"));
    await waitFor(() => expect(useInvestigation.getState().caseId).toBe("CASE-002"));
  });
});
