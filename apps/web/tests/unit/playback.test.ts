import { beforeEach, describe, expect, it } from "vitest";
import { usePlayback } from "@/stores/playback";
import { toEnvelope } from "@/visualization/simulation/fixtureReplay";
import { transactions } from "@/mocks/fixtures/syntheticDemo";

const t0 = transactions[0]!;
const t1 = transactions[1]!;

describe("playback generation guard", () => {
  beforeEach(() => usePlayback.getState().reset());

  it("applies events of the current generation once", () => {
    const g = usePlayback.getState().generation;
    expect(usePlayback.getState().apply(g, toEnvelope(t0))).toBe(true);
    expect(usePlayback.getState().apply(g, toEnvelope(t0))).toBe(false); // duplicate
    expect(usePlayback.getState().events).toHaveLength(1);
  });

  it("drops events from a stale generation after seek", () => {
    const old = usePlayback.getState().generation;
    usePlayback.getState().apply(old, toEnvelope(t0));
    usePlayback.getState().seek("2026-01-01T09:00:00Z");
    expect(usePlayback.getState().events).toHaveLength(0);
    expect(usePlayback.getState().apply(old, toEnvelope(t1))).toBe(false);
  });
});
