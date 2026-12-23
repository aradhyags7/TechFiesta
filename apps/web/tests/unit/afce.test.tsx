import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, renderHook, screen } from "@testing-library/react";
import afceSchema from "../../../../contracts/schemas/v1/engine/afce-result.schema.json";
import allocationSchema from "../../../../contracts/schemas/v1/engine/flow-allocation.schema.json";
import metricsSchema from "../../../../contracts/schemas/v1/engine/search-metrics.schema.json";
import evidenceSchema from "../../../../contracts/schemas/v1/investigation/evidence.schema.json";
import roleSchema from "../../../../contracts/schemas/v1/intelligence/account-role.schema.json";
import type { AfceResult, FlowAllocation, Transaction } from "@/api/generated/contracts";
import { caseRuns, newestRun } from "@/api/queries/caseContext";
import { RunStatus } from "@/components/panels/RunStatus";
import { someIds } from "@/features/afce/View";
import * as fx from "@/mocks/fixtures/syntheticDemo";
import { layoutFlow, type FlowGeometry } from "@/visualization/flow/flowLayout";
import { flowInput, joinRun } from "@/visualization/flow/joinRun";
import { timeExpand, type TimeExpandedFlow } from "@/visualization/flow/timeExpanded";
import { useFlowLayout } from "@/visualization/layouts/useFlowLayout";
import type { LayoutWorkerRequest } from "@/workers/layout.worker";

const tx = (id: string, from: string, to: string, time: string, minor = 10_000, currency = "INR"): Transaction => ({
  schema_version: "1.0.0",
  transaction_id: id,
  source_account_id: from,
  destination_account_id: to,
  amount_minor: minor,
  currency,
  timestamp: `2026-01-01T${time}Z`,
  dataset_id: "synthetic-test",
});
const al = (id: string, transactionId: string, minor: number, currency = "INR", run_id = "R-T"): FlowAllocation => ({
  schema_version: "1.0.0",
  allocation_id: id,
  run_id,
  transaction_id: transactionId,
  amount_minor: minor,
  currency,
});
const transfer = new Map(fx.transactions.map((t) => [t.transaction_id, t]));
const at = (time: string) => `2026-01-01T${time}:00Z`;

/** Every edge of the flow, bands and continuations, points from a box to a later one: Kahn's algorithm visits every box. */
function isAcyclic(flow: TimeExpandedFlow): boolean {
  const edges = [...flow.bands, ...flow.continuations];
  const incoming = new Map(flow.boxes.map((b) => [b.id, 0]));
  for (const e of edges) incoming.set(e.target, incoming.get(e.target)! + 1);
  const ready = flow.boxes.filter((b) => incoming.get(b.id) === 0).map((b) => b.id);
  let visited = 0;
  while (ready.length) {
    const id = ready.pop()!;
    visited++;
    for (const e of edges.filter((x) => x.source === id)) {
      incoming.set(e.target, incoming.get(e.target)! - 1);
      if (incoming.get(e.target) === 0) ready.push(e.target);
    }
  }
  return visited === flow.boxes.length;
}

function follows(record: object, schema: { required: string[]; properties: Record<string, unknown> }) {
  const keys = Object.keys(record);
  expect(keys.filter((k) => !(k in schema.properties)), "fields the contract does not allow").toEqual([]);
  expect(schema.required.filter((k) => !keys.includes(k)), "required fields missing").toEqual([]);
  expect((record as { schema_version: string }).schema_version).toBe("1.0.0");
}

describe("synthetic AFCE records", () => {
  it("follow the contracts", () => {
    fx.afceResults.forEach((r) => follows(r, afceSchema));
    fx.searchMetrics.forEach((m) => follows(m, metricsSchema));
    fx.evidence.forEach((e) => follows(e, evidenceSchema));
    fx.accountRoles.forEach((r) => follows(r, roleSchema));
    for (const a of fx.flowAllocations) {
      follows(a, allocationSchema);
      expect(Number.isSafeInteger(a.amount_minor) && a.amount_minor >= 0).toBe(true);
      expect(a.currency).toMatch(/^[A-Z]{3}$/);
    }
    for (const r of fx.afceResults) {
      expect(new Set(r.allocation_ids).size).toBe(r.allocation_ids.length);
      const listed = fx.flowAllocations.filter((a) => a.run_id === r.run_id).map((a) => a.allocation_id);
      expect(listed.sort()).toEqual([...r.allocation_ids].sort());
      expect(fx.searchMetrics.some((m) => m.run_id === r.run_id)).toBe(true);
    }
  });

  it("never attribute more than was observed", () => {
    for (const a of fx.flowAllocations) {
      const t = transfer.get(a.transaction_id)!;
      expect(a.currency).toBe(t.currency);
      expect(a.amount_minor, a.allocation_id).toBeLessThanOrEqual(t.amount_minor);
    }
    // Some must differ, or the view has nothing to compare.
    expect(fx.flowAllocations.filter((a) => a.amount_minor < transfer.get(a.transaction_id)!.amount_minor).length).toBeGreaterThan(2);
  });

  it("never let an account pass on more attributed money than it received, unless it is the source", () => {
    for (const run of fx.afceResults) {
      const steps = fx.flowAllocations
        .filter((a) => a.run_id === run.run_id)
        .map((a) => ({ a, t: transfer.get(a.transaction_id)! }))
        .sort((x, y) => Date.parse(x.t.timestamp) - Date.parse(y.t.timestamp));
      const receivers = new Set(steps.map((s) => s.t.destination_account_id));
      const held = new Map<string, number>();
      for (const { a, t } of steps) {
        if (receivers.has(t.source_account_id)) {
          const before = held.get(t.source_account_id) ?? 0;
          expect(a.amount_minor, `${run.run_id} ${a.allocation_id}`).toBeLessThanOrEqual(before);
          held.set(t.source_account_id, before - a.amount_minor);
        }
        held.set(t.destination_account_id, (held.get(t.destination_account_id) ?? 0) + a.amount_minor);
      }
    }
  });

  it("include a synthetic 10:40 run that uses only what was known by then", () => {
    const run = fx.afceResults.find((r) => r.snapshot_id === "S2")!;
    const asOf = fx.snapshots.find((s) => s.snapshot_id === "S2")!.as_of;
    expect(asOf).toBe(at("10:40"));
    expect(run.run_id).toMatch(/^SYN-/);
    const allocations = fx.flowAllocations.filter((a) => a.run_id === run.run_id);
    for (const a of allocations) {
      expect(a.allocation_id).toMatch(/^SYN-/);
      expect(transfer.get(a.transaction_id)!.timestamp <= asOf).toBe(true);
    }
    for (const e of fx.evidence.filter((x) => x.run_id === run.run_id)) {
      expect(e.evidence_id).toMatch(/^SYN-/);
      expect(e.observed_at <= asOf).toBe(true);
      expect(e.transaction_ids.every((id) => transfer.get(id)!.timestamp <= asOf)).toBe(true);
    }
    const roles = fx.accountRoles.filter((r) => r.snapshot_id === "S2");
    expect(roles.length).toBeGreaterThan(0);
    for (const r of roles) {
      const active = fx.transactions.some((t) => t.timestamp <= asOf && [t.source_account_id, t.destination_account_id].includes(r.account_id));
      expect(active, r.account_id).toBe(true);
    }
  });
});

describe("time-expanded flow", () => {
  it("draws a loop without a cycle by giving the account a second box", () => {
    const flow = timeExpand([tx("T1", "A", "B", "10:00:00"), tx("T2", "B", "A", "10:01:00"), tx("T3", "A", "C", "10:02:00")], []);
    expect(flow.boxes.map((b) => b.id)).toEqual(["A@start", "B@T1", "A@T2", "C@T3"]);
    expect(flow.bands.find((b) => b.id === "T3")!.source).toBe("A@T2");
    expect(flow.continuations).toEqual([{ id: "A@start>A@T2", source: "A@start", target: "A@T2", account: "A" }]);
    expect(isAcyclic(flow)).toBe(true);
  });

  it("keeps an account in one box while it only receives", () => {
    const flow = timeExpand(fx.transactions.filter((t) => ["TX-0011", "TX-0012", "TX-0015"].includes(t.transaction_id)), []);
    expect(flow.bands.find((b) => b.id === "TX-0012")!.target).toBe("E@TX-0011");
    expect(flow.bands.find((b) => b.id === "TX-0015")!.source).toBe("E@TX-0011");
  });

  it("puts transfers in the same second in ID order, says so, and still has no cycle", () => {
    const flow = timeExpand([tx("T2", "A", "B", "10:00:00"), tx("T1", "B", "A", "10:00:00"), tx("T3", "C", "D", "10:05:00")], []);
    expect(flow.sameSecond).toEqual(["T1", "T2"]);
    expect(flow.bands.map((b) => b.id)).toEqual(["T1", "T2", "T3"]);
    expect(isAcyclic(flow)).toBe(true);
    const selfLoop = timeExpand([tx("T1", "A", "A", "10:00:00"), tx("T2", "A", "A", "10:01:00")], []);
    expect(isAcyclic(selfLoop)).toBe(true);
  });

  it("stays acyclic on a dense network full of loops", () => {
    const ids = ["A", "B", "C", "D", "E"];
    const many = Array.from({ length: 200 }, (_, i) => tx(`T${i}`, ids[i % 5]!, ids[(i * 3 + 1) % 5]!, `10:${String(Math.floor(i / 10)).padStart(2, "0")}:00`));
    expect(isAcyclic(timeExpand(many, []))).toBe(true);
  });

  it("gives a transfer an attributed amount only for a single allocation in its currency", () => {
    const t = [tx("T1", "A", "B", "10:00:00"), tx("T2", "B", "C", "10:01:00"), tx("T3", "C", "D", "10:02:00")];
    const flow = timeExpand(t, [al("X1", "T1", 9_000), al("X2", "T2", 4_000), al("X3", "T2", 6_000), al("X4", "T3", 5_000, "USD")]);
    const band = (id: string) => flow.bands.find((b) => b.id === id)!;
    expect(band("T1").attributedMinor).toBe(9_000);
    expect(band("T2").attributedMinor).toBeNull(); // two allocations: may be alternatives, never added up
    expect(band("T2").allocations.map((a) => a.allocation_id)).toEqual(["X2", "X3"]);
    expect(band("T3").attributedMinor).toBeNull(); // another currency
    expect(band("T1").observedMinor).toBe(10_000);
  });
});

describe("flow layout", () => {
  const r001 = fx.afceResults.find((r) => r.run_id === "R-001")!;
  const input = flowInput(joinRun(r001, fx.flowAllocations, fx.transactions), "INR");
  const flow = timeExpand(input.transactions, input.allocations);

  it("is the same every time, with the flow's own IDs, left to right", async () => {
    const [a, b] = [await layoutFlow(flow), await layoutFlow(flow)];
    expect(b).toEqual(a);
    expect(a.boxes.map((x) => x.id)).toEqual(flow.boxes.map((x) => x.id));
    expect(a.bands.map((x) => x.id).sort()).toEqual(flow.bands.map((x) => x.id).sort());
    for (const band of a.bands) expect(band.x1).toBeGreaterThan(band.x0);
  });

  it("makes band width the observed amount, on one scale for observed and attributed", async () => {
    const g = await layoutFlow(flow);
    const width = (id: string) => g.bands.find((x) => x.id === id)!.width;
    expect(g.scale).toBeCloseTo(36 / 50_000_000);
    expect(width("TX-0003")).toBeCloseTo(36);
    expect(width("TX-0005")).toBeCloseTo(240_000_00 * g.scale);
    expect(width("TX-0008")).toBe(2); // a ₹2,000 transfer is kept visible
  });

  it("returns nothing to draw for an empty flow", async () => {
    expect((await layoutFlow(timeExpand([], []))).boxes).toEqual([]);
  });
});

describe("joining a run", () => {
  it("keeps every reference that does not resolve, and ignores other runs", () => {
    const result: AfceResult = { schema_version: "1.0.0", run_id: "R-T", snapshot_id: "S1", allocation_ids: ["X1", "X2", "X3", "X9"], evidence_ids: [], budget_exhausted: false };
    const joined = joinRun(
      result,
      [al("X1", "T1", 5_000), al("X2", "T1", 6_000), al("X3", "T404", 1_000), al("X9", "T1", 1, "INR", "OTHER-RUN")],
      [tx("T1", "A", "B", "10:00:00")],
    );
    expect(joined.missingAllocations).toEqual(["X9"]);
    expect(joined.missingTransfers).toEqual(["T404"]);
    expect(joined.rows.map((r) => r.onTransfer)).toEqual([2, 2, 1, 0]);
    expect(joined.currencies).toEqual(["INR"]);
  });
});

describe("ID lists in notes", () => {
  it("name a few and count the rest", () => {
    expect(someIds(["a", "b"])).toBe("a, b");
    expect(someIds(["a", "b", "c", "d", "e", "f"])).toBe("a, b, c, d, e, f");
    expect(someIds(["a", "b", "c", "d", "e", "f", "g", "h"])).toBe("a, b, c, d, e and 3 more");
  });
});

describe("which run a case shows", () => {
  const runs = caseRuns(fx.afceResults, fx.snapshots);

  it("is the newest one reached, and none before the first", () => {
    expect(runs.map((r) => r.runId)).toEqual(["SYN-R-002", "R-001"]);
    expect(newestRun(runs, null)).toBe("R-001");
    expect(newestRun(runs, at("10:39"))).toBeNull();
    expect(newestRun(runs, at("10:40"))).toBe("SYN-R-002");
    expect(newestRun(runs, at("10:58"))).toBe("SYN-R-002");
  });

  it("is none when two runs share the newest snapshot", () => {
    const tied = caseRuns(fx.afceResults.map((r) => ({ ...r, snapshot_id: "S3" })), fx.snapshots);
    expect(newestRun(tied, null)).toBeNull();
  });
});

describe("flow layout requests", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });
  const flowA = timeExpand([tx("T1", "A", "B", "10:00:00")], []);
  const flowB = timeExpand([tx("T2", "C", "D", "10:00:00")], []);
  const geometry = (id: string): FlowGeometry => ({ width: 1, height: 1, scale: 1, boxes: [{ id, x0: 0, y0: 0, x1: 1, y1: 1 }], bands: [], continuations: [] });

  it("drop an answer that a newer request has overtaken", () => {
    class FakeWorker {
      static last: FakeWorker;
      posted: LayoutWorkerRequest[] = [];
      onmessage: ((e: { data: unknown }) => void) | null = null;
      onerror = null;
      constructor() {
        FakeWorker.last = this;
      }
      postMessage(m: LayoutWorkerRequest) {
        this.posted.push(m);
      }
      terminate() {}
    }
    vi.stubGlobal("Worker", FakeWorker);
    const { result, rerender } = renderHook(({ flow }) => useFlowLayout(flow), { initialProps: { flow: flowA } });
    rerender({ flow: flowB });
    const [a, b] = FakeWorker.last.posted.map((m) => (m as { version: number }).version);
    expect(a).toBeLessThan(b!);
    expect(result.current.pending).toBe(true);

    act(() => FakeWorker.last.onmessage!({ data: { kind: "flow", version: b, geometry: geometry("B") } }));
    expect(result.current).toMatchObject({ pending: false, geometry: geometry("B") });
    act(() => FakeWorker.last.onmessage!({ data: { kind: "flow", version: a, geometry: geometry("A") } }));
    expect(result.current.geometry).toEqual(geometry("B"));
  });

  it("are skipped in the worker once a newer one arrives", async () => {
    const posted: { kind: string; version: number }[] = [];
    vi.spyOn(window, "postMessage").mockImplementation((m: unknown) => void posted.push(m as { kind: string; version: number }));
    await import("@/workers/layout.worker");
    for (const [version, flow] of [[1, flowA], [2, flowB]] as const) {
      window.dispatchEvent(new MessageEvent("message", { data: { kind: "flow", version, flow } }));
    }
    await vi.waitFor(() => expect(posted).toHaveLength(1));
    await new Promise((done) => setTimeout(done, 50));
    expect(posted).toHaveLength(1);
    expect(posted[0]).toMatchObject({ kind: "flow", version: 2 });
  });
});

describe("run status", () => {
  afterEach(cleanup);
  const run = fx.afceResults.find((r) => r.run_id === "R-001")!;

  it("says Unavailable for missing metrics, never 0", () => {
    render(<RunStatus result={run} metrics={undefined} metricsLoading={false} snapshotAsOf={at("11:00")} />);
    expect(screen.getAllByText("Unavailable")).toHaveLength(3);
    expect(screen.queryByText(/^0/)).toBeNull();
    expect(screen.getByText("Search finished within budget")).toBeTruthy();
  });

  it("marks a run whose search budget ran out as partial", () => {
    render(<RunStatus result={{ ...run, budget_exhausted: true }} metrics={fx.searchMetrics[1]} metricsLoading={false} snapshotAsOf={null} />);
    expect(screen.getByText("Partial run: search budget exhausted")).toBeTruthy();
    expect(screen.getByText("1,284")).toBeTruthy();
  });
});
