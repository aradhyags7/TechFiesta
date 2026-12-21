import { beforeEach, describe, expect, it, vi } from "vitest";
import type { RiskScore } from "@/api/generated/contracts";
import { streamState } from "@/hooks/useStreamState";
import { transactions } from "@/mocks/fixtures/syntheticDemo";
import { generateSyntheticNetwork } from "@/mocks/fixtures/syntheticNetwork";
import { createGeneratedSource, parseFixtureSize } from "@/mocks/generatedSource";
import { ARRIVAL_WINDOW_S, usePlayback } from "@/stores/playback";
import { eventsPerSecond, MAX_MINUTES, transactionsPerMinute } from "@/visualization/charts/series";
import { buildGraphVM, edgeWidthScale, scoresAsOf, type GraphEdgeVM } from "@/visualization/graph/viewModel";
import { layoutNewNodes } from "@/visualization/layouts/stableLayout";
import { buildRequest } from "@/visualization/layouts/useStableLayout";
import { toEnvelope } from "@/visualization/simulation/fixtureReplay";
import { ParticleField, PARTICLE_MS } from "@/visualization/simulation/particles";

const event = (i: number) => toEnvelope(transactions[i]!);

describe("stable layout", () => {
  const place = (count: number, known: ReadonlyMap<string, readonly [number, number]>) => {
    const { nodes, edges } = buildGraphVM({ transactions: transactions.slice(0, count) });
    const ids = nodes.map((n) => n.id);
    const xy = layoutNewNodes(buildRequest(ids, edges, known));
    return new Map(ids.map((id, i) => [id, [xy[i * 2]!, xy[i * 2 + 1]!] as const]));
  };

  it("never moves an account that already has a position", () => {
    const before = place(5, new Map());
    const after = place(17, before);
    expect(after.size).toBeGreaterThan(before.size);
    for (const [id, p] of before) expect(after.get(id)).toEqual(p);
  });

  it("places every account at a finite, distinct position, the same way each time", () => {
    const a = place(17, new Map());
    expect([...a.values()].flat().every(Number.isFinite)).toBe(true);
    expect(new Set([...a.values()].map(String)).size).toBe(a.size);
    expect(place(17, new Map())).toEqual(a);
  });
});

describe("money particles", () => {
  const always = () => true;

  it("caps live particles, counts what it skips and ignores duplicates", () => {
    const field = new ParticleField(2);
    expect(field.add(event(0), 0)).toBe(true);
    expect(field.add(event(0), 0)).toBe(false);
    expect(field.add(event(1), 0)).toBe(true);
    expect(field.add(event(2), 0)).toBe(false);
    expect(field).toMatchObject({ size: 2, skipped: 1 });
  });

  it("keeps the event_id and removes a particle when it arrives", () => {
    const field = new ParticleField();
    const seen: [string, number][] = [];
    field.add(event(0), 0);
    field.step(0, always, (p, progress) => seen.push([p.eventId, progress]));
    field.step(PARTICLE_MS / 2, always, (p, progress) => seen.push([p.eventId, progress]));
    field.step(PARTICLE_MS, always, () => expect.unreachable());
    expect(seen).toEqual([["evt-TX-0001", 0], ["evt-TX-0001", 0.5]]);
    expect(field.size).toBe(0);
  });

  it("waits for accounts to be placed, then gives up", () => {
    const field = new ParticleField();
    field.add(event(0), 0);
    field.step(1000, () => false, () => expect.unreachable());
    expect(field.size).toBe(1);
    field.step(4000, () => false, () => expect.unreachable());
    expect(field.size).toBe(0);
  });

  it("a full field does not stop the store from recording events", () => {
    usePlayback.getState().reset();
    const field = new ParticleField(1);
    const g = usePlayback.getState().generation;
    for (let i = 0; i < 5; i++) {
      usePlayback.getState().apply(g, event(i));
      field.add(event(i), 0);
    }
    expect(field.skipped).toBe(4);
    expect(usePlayback.getState().events).toHaveLength(5);
  });
});

describe("live charts", () => {
  beforeEach(() => void usePlayback.getState().reset());

  it("counts every loaded transaction once, with zeros for quiet minutes", () => {
    const points = transactionsPerMinute(transactions);
    expect(points.reduce((sum, p) => sum + p[1], 0)).toBe(transactions.length);
    expect(points).toHaveLength(79); // 09:40 to 10:58
    expect(points[1]).toEqual([Date.parse("2026-01-01T09:41:00Z"), 0]);
    expect(transactionsPerMinute([])).toEqual([]);
  });

  it("limits the span instead of building endless buckets", () => {
    const old = { ...transactions[0]!, timestamp: "2020-01-01T00:00:00Z" };
    expect(transactionsPerMinute([old, transactions[1]!])).toHaveLength(MAX_MINUTES);
  });

  it("tallies arrivals beyond the display buffer and clears them on seek", () => {
    vi.useFakeTimers({ now: 1_000_000 });
    const net = generateSyntheticNetwork(400).transactions;
    const g = usePlayback.getState().generation;
    for (const t of net) usePlayback.getState().apply(g, toEnvelope(t));
    const { events, arrivals, bufferLimit } = usePlayback.getState();
    expect(events).toHaveLength(bufferLimit);
    expect(arrivals).toEqual([{ second: 1000, count: 800 }]);
    const points = eventsPerSecond(arrivals, 1001);
    expect(points).toHaveLength(ARRIVAL_WINDOW_S);
    expect(points.at(-1)).toEqual([1_000_000, 800]);
    usePlayback.getState().seek("2026-01-01T09:00:00Z");
    expect(usePlayback.getState().arrivals).toEqual([]);
    vi.useRealTimers();
  });
});

describe("view model helpers", () => {
  it("scales edge width within each currency", () => {
    const edge = (observedMinor: number, currency: string) => ({ observedMinor, currency }) as GraphEdgeVM;
    const edges = [edge(100, "INR"), edge(1_000_000, "JPY")];
    const width = edgeWidthScale(edges);
    expect(edges.map(width)).toEqual([6, 6]);
  });

  it("uses only scores that existed at the replay cursor", () => {
    const score = (as_of: string, value: number) => ({ account_id: "B", as_of, score: value }) as RiskScore;
    const all = [score("2026-01-01T11:00:00Z", 0.9), score("2026-01-01T10:00:00Z", 0.4)];
    expect(scoresAsOf(all, "2026-01-01T09:00:00Z")).toEqual([]);
    expect(scoresAsOf(all, "2026-01-01T10:30:00Z").map((s) => s.score)).toEqual([0.4]);
    expect(scoresAsOf(all, null).map((s) => s.score)).toEqual([0.9]);
  });
});

describe("stream state", () => {
  it("reports trouble in any mode and never claims a live source is connected", () => {
    expect(streamState("live", "error")).toBe("disconnected");
    expect(streamState("fixture", "error")).toBe("disconnected");
    expect(streamState("live", "reconnecting")).toBe("reconnecting");
    expect(streamState("live", "idle")).toBe("idle");
    expect(streamState("live", "playing")).toBe("streaming");
    expect(streamState("fixture", "playing")).toBe("fixture");
  });
});

describe("generated network", () => {
  it("is repeatable, valid and labelled synthetic", async () => {
    const net = generateSyntheticNetwork(1000);
    expect(generateSyntheticNetwork(1000)).toEqual(net);
    const accounts = new Set(net.transactions.flatMap((t) => [t.source_account_id, t.destination_account_id]));
    expect(accounts.size).toBe(1000);
    expect(new Set(net.transactions.map((t) => t.transaction_id)).size).toBe(2000);
    expect(net.transactions.every((t) => t.source_account_id !== t.destination_account_id && t.amount_minor > 0)).toBe(true);
    const source = createGeneratedSource(1000);
    expect(source.label).toContain("Synthetic");
    expect((await source.getScenario())?.synthetic).toBe(true);
  });

  it("is off unless asked for", () => {
    expect(parseFixtureSize("synthetic-5000")).toBe(5000);
    expect(parseFixtureSize(undefined)).toBeNull();
    expect(parseFixtureSize("5000")).toBeNull();
  });
});
