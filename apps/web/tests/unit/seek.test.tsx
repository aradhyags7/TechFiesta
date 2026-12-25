/** The seek order: pause, new generation, load the snapshot, reset derived displays, resume. */
import { QueryClient } from "@tanstack/react-query";
import { beforeEach, describe, expect, it } from "vitest";
import type { Snapshot } from "@/api/generated/contracts";
import { transactionsQuery } from "@/api/queries";
import { loadSnapshot, selectionAfterSeek, seekToSnapshot, stepTarget, type LoadedSnapshot } from "@/hooks/useSeek";
import { snapshots, transactions } from "@/mocks/fixtures/syntheticDemo";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";
import { toEnvelope } from "@/visualization/simulation/fixtureReplay";

const playback = () => usePlayback.getState();
const investigation = () => useInvestigation.getState();
const snap = (id: string) => snapshots.find((s) => s.snapshot_id === id)!;
const upTo = (s: Snapshot): LoadedSnapshot => ({ transactions: transactions.filter((t) => t.timestamp <= s.as_of) });
const loads = (s: Snapshot) => Promise.resolve(upTo(s));

function deferred() {
  let resolve!: (v: LoadedSnapshot) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<LoadedSnapshot>((res, rej) => ((resolve = res), (reject = rej)));
  return { promise, resolve, reject };
}

beforeEach(() => {
  playback().reset();
  investigation().reset();
});

describe("seekToSnapshot", () => {
  it("pauses, starts a new generation, loads, then resumes a replay that was playing", async () => {
    playback().play();
    for (const t of transactions.slice(0, 4)) playback().apply(playback().generation, toEnvelope(t));
    const before = playback().generation;
    const load = deferred();

    const done = seekToSnapshot(snap("S2"), () => load.promise);
    expect(playback()).toMatchObject({ generation: before + 1, asOf: snap("S2").as_of, events: [], status: "buffering" });
    expect(investigation().snapshotId).toBe("S2");

    load.resolve(upTo(snap("S2")));
    expect(await done).toBe(true);
    expect(playback().status).toBe("playing");
  });

  it("stays paused when it was not playing", async () => {
    await seekToSnapshot(snap("S1"), loads);
    expect(playback().status).toBe("paused");
  });

  it("ignores a load that finishes after a newer seek", async () => {
    playback().play();
    const slow = deferred();
    const first = seekToSnapshot(snap("S3"), () => slow.promise);
    const second = seekToSnapshot(snap("S1"), loads); // still "buffering", so it resumes too
    expect(await second).toBe(true);
    expect(playback().status).toBe("playing");

    playback().pause();
    investigation().select({ kind: "transaction", id: "TX-0015" });
    slow.resolve(upTo(snap("S3")));
    expect(await first).toBe(false);
    expect(playback()).toMatchObject({ status: "paused", asOf: snap("S1").as_of });
    expect(investigation().snapshotId).toBe("S1");
    expect(investigation().selection).toEqual({ kind: "transaction", id: "TX-0015" }); // not touched by the stale load
  });

  it("stays paused when Pause is pressed while the snapshot loads", async () => {
    playback().play();
    const load = deferred();
    const done = seekToSnapshot(snap("S2"), () => load.promise);
    playback().pause();
    load.resolve(upTo(snap("S2")));
    await done;
    expect(playback().status).toBe("paused");
  });

  it("does not resume when the snapshot fails to load", async () => {
    playback().play();
    investigation().openCase({ caseId: "CASE-001", ringId: "SYN-C1" });
    investigation().select({ kind: "account", id: "B" });
    expect(await seekToSnapshot(snap("S2"), () => Promise.reject(new Error("offline")))).toBe(false);
    expect(playback().status).toBe("paused");
    expect(investigation().selection).toEqual({ kind: "case", id: "CASE-001" });
  });

  it("resets a selection the snapshot does not contain, without opening the inspector", async () => {
    investigation().openCase({ caseId: "CASE-001", ringId: "SYN-C1" });
    investigation().select({ kind: "transaction", id: "TX-0015" }); // 10:52
    investigation().setInspectorOpen(false);
    await seekToSnapshot(snap("S1"), loads);
    expect(investigation().selection).toEqual({ kind: "case", id: "CASE-001" });
    expect(investigation().inspectorOpen).toBe(false);
  });

  it("drops events of the generation before the seek", async () => {
    playback().play();
    const old = playback().generation;
    await seekToSnapshot(snap("S1"), loads);
    const later = transactions.find((t) => t.timestamp > snap("S1").as_of)!;
    expect(playback().apply(old, toEnvelope(later))).toBe(false);
    expect(playback()).toMatchObject({ asOf: snap("S1").as_of, events: [] });
  });
});

describe("selectionAfterSeek", () => {
  const s1 = upTo(snap("S1")).transactions;
  const back = { kind: "case", id: "CASE-001" } as const;

  it("keeps what the snapshot contains", () => {
    expect(selectionAfterSeek({ kind: "account", id: "B" }, s1, "CASE-001")).toEqual({ kind: "account", id: "B" });
    expect(selectionAfterSeek({ kind: "transaction", id: "TX-0005" }, s1, "CASE-001")).toEqual({ kind: "transaction", id: "TX-0005" });
    expect(selectionAfterSeek({ kind: "ring", id: "SYN-C1" }, s1, "CASE-001")).toEqual({ kind: "ring", id: "SYN-C1" });
    expect(selectionAfterSeek({ kind: "none" }, s1, "CASE-001")).toEqual({ kind: "none" });
  });

  it("goes back to the case for anything later, or bound to a run", () => {
    expect(selectionAfterSeek({ kind: "account", id: "F" }, s1, "CASE-001")).toEqual(back); // F's first transfer is 10:52
    expect(selectionAfterSeek({ kind: "transaction", id: "TX-0015" }, s1, "CASE-001")).toEqual(back);
    expect(selectionAfterSeek({ kind: "allocation", id: "AL-001" }, s1, "CASE-001")).toEqual(back);
    expect(selectionAfterSeek({ kind: "evidence", id: "EV-001" }, s1, "CASE-001")).toEqual(back);
    expect(selectionAfterSeek({ kind: "account", id: "B" }, null, "CASE-001")).toEqual(back);
    expect(selectionAfterSeek({ kind: "account", id: "F" }, s1, null)).toEqual({ kind: "none" });
  });
});

describe("stepTarget", () => {
  const sorted = [snap("S1"), snap("S2"), snap("S3")];
  it("finds the nearest snapshot after or before the cursor", () => {
    expect(stepTarget(sorted, "2026-01-01T10:44:00Z", 1)?.snapshot_id).toBe("S3");
    expect(stepTarget(sorted, "2026-01-01T10:44:00Z", -1)?.snapshot_id).toBe("S2");
    expect(stepTarget(sorted, snap("S2").as_of, -1)?.snapshot_id).toBe("S1");
    expect(stepTarget(sorted, snap("S3").as_of, 1)).toBeUndefined();
    expect(stepTarget(sorted, snap("S1").as_of, -1)).toBeUndefined();
  });
  it("starts at either end without a cursor", () => {
    expect(stepTarget(sorted, null, 1)?.snapshot_id).toBe("S1");
    expect(stepTarget(sorted, null, -1)?.snapshot_id).toBe("S3");
  });
});

describe("loadSnapshot", () => {
  it("caches the snapshot's transfers, and nothing after it", async () => {
    const qc = new QueryClient();
    const { transactions: loaded } = await loadSnapshot(qc, snap("S1"), "SYN-C1");
    expect(loaded.length).toBeGreaterThan(0);
    expect(loaded.every((t) => t.timestamp <= snap("S1").as_of)).toBe(true);
    // The key comes from the query the seek fills; since main's e67dd3b it ends with the page cursor (null: the first page).
    expect(qc.getQueryData(transactionsQuery(snap("S1").as_of).queryKey)).toEqual(loaded);
    expect(qc.getQueryData(["roles", "SYN-C1", "S1"])).toEqual([]);
  });
});
