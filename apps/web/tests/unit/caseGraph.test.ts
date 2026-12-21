/** The plain functions behind the case graph: neighbourhoods, filters, path focus, curves and layout. */
import { beforeEach, describe, expect, it } from "vitest";
import type { Transaction } from "@/api/generated/contracts";
import { accountRoles, candidateRings, flowAllocations, riskScores, transactions } from "@/mocks/fixtures/syntheticDemo";
import { NO_FILTERS, useInvestigation, type Filters } from "@/stores/investigation";
import { parseMajor } from "@/utils/money";
import { filterGraph, isFiltered } from "@/visualization/graph/filterGraph";
import { moneyPath } from "@/visualization/graph/moneyPath";
import { loadedNeighborhood } from "@/visualization/graph/neighborhood";
import { buildGraphVM, parallelCurves, scoresAsOf, type GraphVM } from "@/visualization/graph/viewModel";
import { timeLayout } from "@/visualization/layouts/timeLayout";

const ring = candidateRings.find((r) => r.ring_id === "SYN-C1" && r.snapshot_id === "S3")!.account_ids;
const around = loadedNeighborhood(transactions, ring, {});
const graph = buildGraphVM({
  transactions,
  riskScores: scoresAsOf(riskScores, null),
  roles: accountRoles,
  allocations: flowAllocations,
  accountFilter: around.accounts,
});
const sorted = (ids: Iterable<string>) => [...ids].sort();
const accounts = (g: GraphVM) => sorted(g.nodes.map((n) => n.id));
const transfers = (g: GraphVM) => sorted(g.edges.map((e) => e.id));

const tx = (id: string, from: string, to: string, time: string, extra: Partial<Transaction> = {}): Transaction => ({
  schema_version: "1.0.0",
  transaction_id: id,
  source_account_id: from,
  destination_account_id: to,
  amount_minor: 100,
  currency: "INR",
  timestamp: `2026-01-01T${time}:00Z`,
  dataset_id: "synthetic-test",
  ...extra,
});

describe("loaded neighbourhood", () => {
  it("shows the ring and its direct counterparties, and counts what it leaves out", () => {
    expect(sorted(around.accounts)).toEqual(["A", "B", "C", "D", "E", "F", "M", "Y3"]);
    expect([...around.hidden]).toEqual(expect.arrayContaining([["M", 1], ["Y3", 1]]));
    expect(around.hidden.size).toBe(2);
  });

  it("expands an account from loaded transfers and collapses it again", () => {
    const wider = loadedNeighborhood(transactions, ring, { M: true });
    expect(wider.accounts.has("X6")).toBe(true);
    expect(wider.accounts.has("X1")).toBe(false); // X6 itself is not expanded
    expect(loadedNeighborhood(transactions, ring, { M: true, X6: true }).accounts.has("X1")).toBe(true);
    // Hiding M's neighbours hides whatever was only reachable through them, even if it stays expanded.
    expect(sorted(loadedNeighborhood(transactions, ring, { M: false, X6: true }).accounts)).toEqual(sorted(around.accounts));
  });

  it("collapsing a ring account keeps the ring and drops only its own counterparties", () => {
    const less = loadedNeighborhood(transactions, ring, { B: false });
    expect(sorted(less.accounts)).toEqual(["B", "C", "D", "E", "F", "Y3"]);
    expect(less.hidden.get("B")).toBe(2); // A and M
  });

  it("names ring accounts that have no loaded transfer", () => {
    const early = transactions.filter((t) => t.timestamp <= "2026-01-01T10:40:00Z");
    expect(loadedNeighborhood(early, ring, {}).withoutTransfers).toEqual(["F"]);
  });
});

describe("filters", () => {
  const apply = (f: Partial<Filters>) => filterGraph(graph, { ...NO_FILTERS, ...f });

  it("returns the same graph when nothing is filtered", () => {
    expect(isFiltered(NO_FILTERS)).toBe(false);
    expect(apply({})).toBe(graph);
  });

  it("filters by role, with its own choice for accounts without one", () => {
    expect(accounts(apply({ roles: ["bystander", "unknown"] }))).toEqual(["A", "M"]);
    expect(accounts(apply({ roles: ["none"] }))).toEqual(["Y3"]);
  });

  it("never treats a missing score as 0", () => {
    expect(accounts(apply({ maxRisk: 0.3 }))).toEqual(["A", "M"]); // A has no score and is still allowed
    expect(accounts(apply({ maxRisk: 0.3, unscored: false }))).toEqual(["M"]);
    expect(accounts(apply({ minRisk: 0.83, unscored: false }))).toEqual(["B", "E", "F"]);
  });

  it("filters transfers by time, inclusive, and drops accounts left without one", () => {
    const g = apply({ from: "2026-01-01T10:31:00Z", to: "2026-01-01T10:33:59Z" });
    expect(transfers(g)).toEqual(["TX-0011", "TX-0012"]);
    expect(accounts(g)).toEqual(["C", "D", "E"]);
  });

  it("filters by attributed amount and leaves the amounts alone", () => {
    expect(transfers(apply({ edgeKinds: ["observed"] }))).toEqual(["TX-0016"]);
    const allocated = apply({ edgeKinds: ["allocated"] });
    expect(allocated.edges).toHaveLength(7);
    expect(allocated.edges.every((e) => graph.edges.includes(e))).toBe(true); // the same objects, untouched
    expect(apply({ edgeKinds: [] }).nodes).toEqual([]);
  });

  it("compares amounts within one currency only", () => {
    const mixed = buildGraphVM({
      transactions: [tx("T1", "A", "B", "10:00", { amount_minor: 500 }), tx("T2", "B", "C", "10:01", { amount_minor: 900_000, currency: "JPY" })],
    });
    expect(transfers(filterGraph(mixed, { ...NO_FILTERS, currency: "INR", minAmountMinor: 500 }))).toEqual(["T1"]);
    expect(transfers(filterGraph(mixed, { ...NO_FILTERS, currency: "INR", minAmountMinor: 501 }))).toEqual([]);
  });
});

describe("path focus", () => {
  it("follows money forwards and backwards from an account", () => {
    const path = moneyPath(graph.edges, { kind: "account", id: "B" })!;
    expect(sorted(path.transactions)).toEqual(["TX-0003", "TX-0005", "TX-0006", "TX-0008", "TX-0011", "TX-0012", "TX-0015"]);
    expect(path.accounts.has("Y3")).toBe(false); // it paid F, which is not on a path through B
  });

  it("starts from the time of a selected transfer", () => {
    const path = moneyPath(graph.edges, { kind: "transaction", id: "TX-0011" })!;
    expect(sorted(path.transactions)).toEqual(["TX-0003", "TX-0005", "TX-0011", "TX-0015"]);
  });

  it("never goes back in time", () => {
    const { edges } = buildGraphVM({ transactions: [tx("LATE", "A", "B", "10:30"), tx("EARLY", "B", "C", "10:00"), tx("OK", "B", "D", "10:31")] });
    expect(sorted(moneyPath(edges, { kind: "account", id: "A" })!.transactions)).toEqual(["LATE", "OK"]);
    expect(sorted(moneyPath(edges, { kind: "account", id: "C" })!.transactions)).toEqual(["EARLY"]);
  });

  it("handles cycles and transfers with the same timestamp", () => {
    const { edges } = buildGraphVM({ transactions: [tx("T3", "C", "A", "10:00"), tx("T2", "B", "C", "10:00"), tx("T1", "A", "B", "10:00")] });
    expect(sorted(moneyPath(edges, { kind: "account", id: "A" })!.transactions)).toEqual(["T1", "T2", "T3"]);
  });

  it("is empty for anything that is not in the graph", () => {
    expect(moneyPath(graph.edges, { kind: "none" })).toBeNull();
    expect(moneyPath(graph.edges, { kind: "account", id: "X9" })).toBeNull();
    expect(moneyPath(graph.edges, { kind: "transaction", id: "TX-0001" })).toBeNull();
  });
});

describe("parallel transfers", () => {
  it("each get their own curve, in both directions, and single ones stay straight", () => {
    const { edges } = buildGraphVM({
      transactions: [tx("T1", "A", "B", "10:00"), tx("T2", "A", "B", "10:01"), tx("T3", "B", "A", "10:02"), tx("T4", "B", "C", "10:03")],
    });
    const curves = parallelCurves(edges);
    expect(curves.get("T4")).toBe(0);
    // Seen from A's side, so the reversed transfer is turned around before comparing.
    expect(new Set([curves.get("T1"), curves.get("T2"), -curves.get("T3")! + 0]).size).toBe(3);
  });
});

describe("time-ordered layout", () => {
  it("places every sender left of an account it paid first", () => {
    const at = timeLayout(graph);
    const x = (id: string) => at.get(id)![0];
    expect(at.size).toBe(graph.nodes.length);
    expect([x("A"), x("B"), x("C"), x("E"), x("F")]).toEqual([...new Set([x("A"), x("B"), x("C"), x("E"), x("F")])].sort((a, b) => a - b));
    expect(x("D")).toBe(x("C"));
    expect(x("Y3")).toBeLessThan(x("F"));
  });

  it("wraps a long column instead of drawing a strip, and keeps the steps apart", () => {
    const many = Array.from({ length: 200 }, (_, i) => tx(`T${i}`, "HUB", `P${i}`, "10:00"));
    const g = buildGraphVM({ transactions: [...many, tx("LAST", "P0", "END", "10:01")] });
    const at = timeLayout(g);
    const [xs, ys] = [0, 1].map((axis) => [...at.values()].map((p) => p[axis]!));
    const ratio = (Math.max(...xs!) - Math.min(...xs!)) / (Math.max(...ys!) - Math.min(...ys!));
    expect(ratio).toBeGreaterThan(1);
    expect(ratio).toBeLessThan(3);
    expect(new Set([...at.values()].map(String)).size).toBe(202);
    const middle = many.map((t) => at.get(t.destination_account_id)![0]);
    expect(at.get("HUB")![0]).toBeLessThan(Math.min(...middle));
    expect(at.get("END")![0]).toBeGreaterThan(Math.max(...middle));
  });

  it("gives each account its own place, the same way each time, even in a cycle", () => {
    const cycle = buildGraphVM({ transactions: [tx("T1", "A", "B", "10:00"), tx("T2", "B", "C", "10:01"), tx("T3", "C", "A", "10:02")] });
    for (const g of [graph, cycle]) {
      const at = timeLayout(g);
      expect(new Set([...at.values()].map(String)).size).toBe(g.nodes.length);
      expect(timeLayout(g)).toEqual(at);
    }
  });
});

describe("typed amounts", () => {
  it("become exact minor units, or nothing", () => {
    expect(parseMajor("2,40,000.50", "INR")).toBe(24_000_050);
    expect(parseMajor("0.29", "INR")).toBe(29); // 0.29 * 100 is 28.999… in floating point
    expect(parseMajor("12.", "INR")).toBe(1200);
    expect(parseMajor("500", "JPY")).toBe(500);
    for (const bad of ["", "abc", "-5", "1.234", "1e5", "99999999999999999"]) expect(parseMajor(bad, "INR")).toBeNull();
    expect(parseMajor("5.5", "JPY")).toBeNull();
  });
});

describe("case view state", () => {
  const store = () => useInvestigation.getState();
  beforeEach(() => store().reset());

  it("starts fresh for another case and is kept for the same one", () => {
    store().openCase({ caseId: "CASE-001", ringId: "SYN-C1" });
    store().setFilters({ minRisk: 0.5 });
    store().setExpanded("M", true);
    store().openCase({ caseId: "CASE-001", ringId: "SYN-C1" });
    expect(store()).toMatchObject({ filters: { minRisk: 0.5 }, expansion: { M: true } });
    store().openCase({ caseId: "CASE-002", ringId: "SYN-C2" });
    expect(store().filters).toEqual(NO_FILTERS);
    expect(store().expansion).toEqual({});
  });
});
