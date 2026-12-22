import { describe, expect, it } from "vitest";
import { buildGraphVM } from "@/visualization/graph/viewModel";
import { flowAllocations, transactions } from "@/mocks/fixtures/syntheticDemo";
import { resolveRefs } from "@/utils/references";

describe("buildGraphVM", () => {
  it("keeps observed and attributed amounts separate", () => {
    const vm = buildGraphVM({ transactions, allocations: flowAllocations.filter((a) => a.run_id === "R-001") });
    const e = vm.edges.find((x) => x.id === "TX-0011")!;
    expect(e.observedMinor).toBe(23_500_000);
    expect(e.allocatedMinor).toBe(18_000_000);
    const bg = vm.edges.find((x) => x.id === "TX-0001")!;
    expect(bg.allocatedMinor).toBeUndefined();
  });

  it("never picks one of several allocations on a transfer", () => {
    // Both runs name TX-0011. Mixed like this they stand for allocations that may be alternatives.
    const e = buildGraphVM({ transactions, allocations: flowAllocations }).edges.find((x) => x.id === "TX-0011")!;
    expect(e.allocationCount).toBe(2);
    expect(e.allocatedMinor).toBeUndefined();
    expect(e.allocationId).toBeUndefined();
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

describe("resolveRefs", () => {
  it("reports dangling references", () => {
    const r = resolveRefs(["a", "b"], [{ id: "a" }], (x) => x.id);
    expect(r.missing).toEqual(["b"]);
  });
});
