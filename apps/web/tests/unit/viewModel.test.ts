import { describe, expect, it } from "vitest";
import { buildGraphVM, ringScoreAsOf } from "@/visualization/graph/viewModel";
import { candidateRings, flowAllocations, snapshots, transactions } from "@/mocks/fixtures/syntheticDemo";
import { resolveRefs } from "@/utils/references";

describe("buildGraphVM", () => {
  it("keeps observed and attributed amounts separate", () => {
    const vm = buildGraphVM({ transactions, allocations: flowAllocations });
    const e = vm.edges.find((x) => x.id === "TX-0011")!;
    expect(e.observedMinor).toBe(23_500_000);
    expect(e.allocatedMinor).toBe(23_500_000);
    const bg = vm.edges.find((x) => x.id === "TX-0001")!;
    expect(bg.allocatedMinor).toBeUndefined();
  });

  it("leaves missing scores undefined instead of 0", () => {
    const vm = buildGraphVM({ transactions });
    expect(vm.nodes.every((n) => n.riskScore === undefined)).toBe(true);
  });

  it("keeps one edge per transaction ID", () => {
    const vm = buildGraphVM({ transactions });
    expect(new Set(vm.edges.map((e) => e.id)).size).toBe(transactions.length);
  });
});

describe("ringScoreAsOf", () => {
  const c1 = (asOf: string | null, status: "idle" | "playing" | "paused" = "paused", rings = candidateRings) =>
    ringScoreAsOf(["C1"], rings, snapshots, { status, asOf });

  it("hides the score until the replay reaches the ring's snapshot", () => {
    expect(c1("2026-01-01T10:15:00Z")).toBeUndefined();
    expect(c1("2026-01-01T10:59:59Z")).toBeUndefined();
    expect(c1("2026-01-01T11:00:00Z")).toBe(0.87);
  });

  it("shows the latest score with no replay, but not once play is pressed", () => {
    expect(c1(null, "idle")).toBe(0.87);
    expect(c1(null, "playing")).toBeUndefined();
  });

  it("uses the newest snapshot already reached", () => {
    const rings = [...candidateRings, { ...candidateRings[0]!, snapshot_id: "S2", score: 0.7 }];
    expect(c1("2026-01-01T10:45:00Z", "paused", rings)).toBe(0.7);
    expect(c1("2026-01-01T11:00:00Z", "paused", rings)).toBe(0.87);
  });

  it("stays hidden during a replay when the snapshot's time is unknown", () => {
    const rings = [{ ...candidateRings[0]!, snapshot_id: "S9" }];
    expect(c1("2026-01-01T11:00:00Z", "paused", rings)).toBeUndefined();
  });
});

describe("resolveRefs", () => {
  it("reports dangling references", () => {
    const r = resolveRefs(["a", "b"], [{ id: "a" }], (x) => x.id);
    expect(r.missing).toEqual(["b"]);
  });
});
