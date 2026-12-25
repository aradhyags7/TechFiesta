/** Nexus: rings, links and supplied operations at the cursor, solid vs dashed link styles, keyboard picking, opening a ring's case. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setSource } from "@/api/client";
import type { CandidateRing, NetworkLink, Operation, Snapshot } from "@/api/generated/contracts";
import { ApiProblem } from "@/api/http";
import { mockSource } from "@/api/mockSource";
import { Providers } from "@/app/providers";
import { routes } from "@/app/router";
import { LINK_TIME_NOTE, OPERATIONS_NOTE } from "@/features/nexus/View";
import { candidateRings, networkLinks, snapshots } from "@/mocks/fixtures/syntheticDemo";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";
import { linkDash, metaGraph, operationsShown } from "@/utils/nexus";
import { NexusSvg } from "@/visualization/graph/NexusGraph";

vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));

const IDLE = { status: "idle" as const, asOf: null };

describe("metaGraph", () => {
  it("shows the fixture's two rings and both supplied links as they are", () => {
    const g = metaGraph(candidateRings, snapshots, networkLinks, IDLE);
    expect(g.rings.map((r) => r.id)).toEqual(["SYN-C1", "SYN-C2"]);
    expect(g.links.map((l) => l.kind).sort()).toEqual(["observed_transfer", "similarity"]);
    expect(g.hiddenLinks).toBe(0);
  });

  it("shows nothing before the replay reaches a ring record, and a link only once both rings show", () => {
    expect(metaGraph(candidateRings, snapshots, networkLinks, { status: "paused", asOf: "2026-01-01T10:20:00Z" }).rings).toEqual([]);
    expect(metaGraph(candidateRings, snapshots, networkLinks, { status: "playing", asOf: null }).rings).toEqual([]);
    // Test-only: a third ring that appears later holds its link back.
    const V = "1.0.0";
    const snaps = [...snapshots, { schema_version: V, snapshot_id: "T9", as_of: "2026-01-01T12:00:00Z" } as Snapshot];
    const rings = [...candidateRings, { ...candidateRings[0]!, ring_id: "TEST-R3", snapshot_id: "T9" } as CandidateRing];
    const links: NetworkLink[] = [...networkLinks, { schema_version: V, source_ring_id: "SYN-C1", target_ring_id: "TEST-R3", kind: "shared_identifier", evidence_ids: [] }];
    const g = metaGraph(rings, snaps, links, { status: "paused", asOf: "2026-01-01T11:30:00Z" });
    expect(g.rings.map((r) => r.id)).toEqual(["SYN-C1", "SYN-C2"]);
    expect(g.hiddenLinks).toBe(1);
  });

  it("lays rings out the same way every time", () => {
    const a = metaGraph(candidateRings, snapshots, networkLinks, IDLE).rings.map((r) => [r.x, r.y]);
    const b = metaGraph(candidateRings, snapshots, networkLinks, IDLE).rings.map((r) => [r.x, r.y]);
    expect(a).toEqual(b);
  });
});

// Test-only operations: the fixture has none, and none ships.
const op = (operation_id: string, ring_ids: string[], evidence_ids: string[] = []): Operation => ({ schema_version: "1.0.0", operation_id, ring_ids, evidence_ids });

describe("operationsShown", () => {
  it("lists an operation once all its rings show, in ID order, and counts the rest as waiting", () => {
    const g = metaGraph(candidateRings, snapshots, networkLinks, IDLE);
    const ops = [op("TEST-OP2", ["SYN-C1", "TEST-R3"]), op("TEST-OP1", ["SYN-C2", "SYN-C1"])];
    expect(operationsShown(ops, g)).toEqual({ shown: [ops[1]], waiting: 1 });
    expect(operationsShown(ops, metaGraph(candidateRings, snapshots, networkLinks, { status: "paused", asOf: "2026-01-01T10:20:00Z" }))).toEqual({ shown: [], waiting: 2 });
    expect(operationsShown([], g)).toEqual({ shown: [], waiting: 0 });
  });
});

describe("link styles", () => {
  afterEach(cleanup);
  it("draws observed transfers and shared identifiers solid and similarity dashed", () => {
    expect([linkDash("observed_transfer"), linkDash("shared_identifier"), linkDash("similarity")]).toEqual([0, 0, 1]);
    // Test-only shared-identifier link; the fixture keeps its two links.
    const links: NetworkLink[] = [
      ...networkLinks,
      { schema_version: "1.0.0", source_ring_id: "SYN-C1", target_ring_id: "SYN-C2", kind: "shared_identifier", evidence_ids: ["EV-001"] },
    ];
    const g = metaGraph(candidateRings, snapshots, links, IDLE);
    const onPick = vi.fn();
    render(<NexusSvg graph={g} focus={null} openRing={null} onPick={onPick} />);
    const group = screen.getByRole("group", { name: "Ring network: 2 rings, 3 supplied links" });
    const dash = (kind: string) => group.querySelector(`path[data-kind="${kind}"]`)!.getAttribute("stroke-dasharray");
    expect(dash("observed_transfer")).toBeNull();
    expect(dash("shared_identifier")).toBeNull();
    expect(dash("similarity")).toBe("6 4");
    const ring = within(group).getByRole("button", { name: "Ring SYN-C2" });
    fireEvent.keyDown(ring, { key: "Enter" });
    expect(onPick).toHaveBeenCalledWith("SYN-C2");
  });
});

describe("Nexus view", () => {
  async function open() {
    const router = createMemoryRouter(routes, { initialEntries: ["/nexus?case_id=CASE-001"] });
    render(<Providers><RouterProvider router={router} /></Providers>);
    await waitFor(() => expect(useInvestigation.getState().caseId).toBe("CASE-001"));
    await screen.findByRole("group", { name: /^Ring network: 2 rings, 2 supplied links/ });
    return router;
  }

  beforeEach(() => {
    useInvestigation.getState().reset();
    usePlayback.getState().reset();
  });
  afterEach(() => {
    cleanup();
    setSource(mockSource);
  });

  const opsStatus = () => screen.getByRole("status", { name: "Operations" }).textContent;
  const ringOps = () => within(screen.getByRole("region", { name: "Supplied operations naming this ring" }));

  it("starts on the open case's ring, with a legend and the link time note", async () => {
    await open();
    expect(screen.getByRole("heading", { name: "Ring SYN-C1" })).toBeTruthy();
    const legend = within(screen.getByRole("list", { name: "Link legend" }));
    expect(legend.getByText(/Observed transfer · solid/)).toBeTruthy();
    expect(legend.getByText(/Shared identifier \(verified\) · solid/)).toBeTruthy();
    expect(legend.getByText(/Inferred similarity \(lead\) · dashed/)).toBeTruthy();
    expect(screen.getByText(new RegExp(LINK_TIME_NOTE.replace(/[.()]/g, "\\$&")))).toBeTruthy();
  });

  it("lists a picked ring's links with evidence and opens its case in Network Explorer", async () => {
    const router = await open();
    fireEvent.click(screen.getByRole("button", { name: "Ring SYN-C2" }));
    expect(screen.getByRole("heading", { name: "Ring SYN-C2" })).toBeTruthy();
    const transfer = screen.getByLabelText("SYN-C2 to SYN-C1, Observed transfer");
    expect(await within(transfer).findByText(/^EV-004/)).toBeTruthy();
    const similar = screen.getByLabelText("SYN-C1 to SYN-C2, Inferred similarity (lead)");
    expect(within(similar).getByText("No evidence listed")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Open CASE-002 in Network Explorer" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/explorer"));
    await waitFor(() => expect(useInvestigation.getState().caseId).toBe("CASE-002"));
  });

  it("offers the links as a table", async () => {
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Show table" }));
    const table = within(screen.getByRole("table", { name: "Supplied ring links" }));
    expect(table.getByText("EV-004")).toBeTruthy();
    expect(table.getByText("none supplied")).toBeTruthy();
  });

  it("is Unavailable before the replay reaches a ring record", async () => {
    await open();
    usePlayback.setState({ status: "paused", asOf: "2026-01-01T10:20:00Z", generation: usePlayback.getState().generation + 1 });
    expect(await screen.findByText("Unavailable: no ring record up to 10:20:00 UTC")).toBeTruthy();
    // With no ring shown, the empty state still says what became of the operations.
    expect(screen.getByText(/None are made up here\. Operations: Unavailable: the synthetic fixture has no operation records\./)).toBeTruthy();
  });

  it("says the fixture has no operations, and groups no rings", async () => {
    await open();
    expect(opsStatus()).toBe("Operations: Unavailable: the synthetic fixture has no operation records.");
    expect(screen.getByText(OPERATIONS_NOTE)).toBeTruthy();
    expect(ringOps().getByText("Operations: Unavailable: the synthetic fixture has no operation records.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("lists supplied operations with their rings and evidence, and holds back one whose ring has not shown", async () => {
    setSource({ ...mockSource, listOperations: () => Promise.resolve([op("TEST-OP1", ["SYN-C1", "SYN-C2"], ["EV-004"]), op("TEST-OP2", ["SYN-C1", "TEST-R3"])]) });
    await open();
    await waitFor(() => expect(opsStatus()).toBe("Operations: 2 supplied, 1 waits for a ring."));
    const item = within(ringOps().getByLabelText("Operation TEST-OP1"));
    expect(await item.findByText(/^EV-004/)).toBeTruthy();
    expect(ringOps().queryByLabelText("Operation TEST-OP2")).toBeNull();
    fireEvent.click(item.getByRole("button", { name: "Pick ring SYN-C2" }));
    expect(screen.getByRole("heading", { name: "Ring SYN-C2" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show table" }));
    const table = within(screen.getByRole("table", { name: "Supplied operations" }));
    expect(table.getByText("TEST-OP1")).toBeTruthy();
    expect(table.queryByText("TEST-OP2")).toBeNull();
    expect(table.getByText("not supplied")).toBeTruthy();
  });

  it("says none were supplied when the API answers an empty list", async () => {
    setSource({ ...mockSource, listOperations: () => Promise.resolve([]) });
    await open();
    await waitFor(() => expect(opsStatus()).toBe("Operations: none supplied."));
    expect(ringOps().getByText("No supplied operation names this ring.")).toBeTruthy();
  });

  it("shows the API's error for operations, keeps the rings, and offers Try again", async () => {
    const listOperations = vi.fn(() => Promise.reject(new ApiProblem(500, "internal", "boom", "req-1", null)));
    setSource({ ...mockSource, listOperations });
    await open();
    await waitFor(() => expect(opsStatus()).toBe("Operations: couldn't load (HTTP 500 · internal · boom)."), { timeout: 5_000 });
    expect(screen.getByRole("heading", { name: "Ring SYN-C1" })).toBeTruthy();
    const calls = listOperations.mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(listOperations.mock.calls.length).toBeGreaterThan(calls));
  });
});
