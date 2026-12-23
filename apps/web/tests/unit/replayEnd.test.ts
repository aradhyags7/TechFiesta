/** After the last transfer, the replay clock runs on to the last snapshot with no event, then stops. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { snapshots, transactions } from "@/mocks/fixtures/syntheticDemo";
import { usePlayback } from "@/stores/playback";
import { createFixtureReplay, toEnvelope, type ReplayDriver } from "@/visualization/simulation/fixtureReplay";
import { STALL_MS, watchReplay } from "@/visualization/simulation/replayWatch";

const store = () => usePlayback.getState();
const at = (hhmm: string) => `2026-01-01T${hhmm}:00Z`;
const lastTransfer = [...transactions].sort((a, b) => a.timestamp.localeCompare(b.timestamp)).at(-1)!;
const lastSnapshot = snapshots.at(-1)!;
let driver: ReplayDriver | null = null;
let unwatch = () => {};
let warn: ReturnType<typeof vi.spyOn>;

/** Starts the driver the way the bottom bar does: on play. */
function play(endAt?: string) {
  store().play();
  driver = createFixtureReplay(transactions, { endAt });
  driver.start();
}

beforeEach(() => {
  vi.useFakeTimers();
  store().reset();
  store().setSpeed(1); // reset keeps the speed
  warn = vi.spyOn(console, "warn").mockImplementation(() => {});
  vi.spyOn(console, "debug").mockImplementation(() => {});
});
afterEach(() => {
  driver?.stop();
  driver = null;
  unwatch();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("advanceClock", () => {
  it("moves only the cursor, and only forward", () => {
    const g = store().generation;
    store().apply(g, toEnvelope(lastTransfer));
    expect(store().advanceClock(g, lastSnapshot.as_of)).toBe(true);
    expect(store()).toMatchObject({ asOf: lastSnapshot.as_of, events: [toEnvelope(lastTransfer)] });
    expect(store().seen.size).toBe(1);
    expect(store().advanceClock(g, at("10:30"))).toBe(false);
    expect(store().advanceClock(g, lastSnapshot.as_of)).toBe(false);
    expect(store().asOf).toBe(lastSnapshot.as_of);
  });

  it("ignores an older generation", () => {
    const old = store().generation;
    store().seek(at("10:15"));
    expect(store().advanceClock(old, lastSnapshot.as_of)).toBe(false);
    expect(store().asOf).toBe(at("10:15"));
  });
});

describe("the fixture replay's end", () => {
  it("fixture: the last snapshot comes after the last transfer", () => {
    expect(lastTransfer.timestamp).toBe(at("10:58"));
    expect(lastSnapshot.as_of).toBe(at("11:00"));
  });

  it("runs the clock on to the last snapshot, then ends, with no extra event", () => {
    store().setSpeed(8);
    play(lastSnapshot.as_of);
    while (store().events.length < transactions.length) vi.advanceTimersByTime(10);
    expect(store()).toMatchObject({ asOf: lastTransfer.timestamp, status: "playing" });

    vi.advanceTimersByTime(60_000);
    expect(store()).toMatchObject({ asOf: lastSnapshot.as_of, status: "ended" });
    expect(store().events).toHaveLength(transactions.length);
    expect(store().seen.size).toBe(transactions.length);
    expect(store().events.at(-1)!.event_id).toBe(`evt-${lastTransfer.transaction_id}`);
  });

  it("still ends at the last transfer without an end time", () => {
    store().setSpeed(8);
    play();
    vi.advanceTimersByTime(60_000);
    expect(store()).toMatchObject({ asOf: lastTransfer.timestamp, status: "ended" });
  });

  it("keeps the empty-replay warning quiet through a gap longer than its limit", () => {
    unwatch = watchReplay((from) => transactions.filter((t) => !from || t.timestamp > from).length);
    const end = at("11:30"); // 32 simulated minutes after the last transfer: 4.8 s at 1x
    store().seek(lastTransfer.timestamp); // nothing left to deliver, only the clock to run
    play(end);
    vi.advanceTimersByTime(STALL_MS + 500);
    expect(store()).toMatchObject({ status: "playing", asOf: lastTransfer.timestamp });
    vi.advanceTimersByTime(STALL_MS);
    expect(store()).toMatchObject({ status: "ended", asOf: end });
    expect(store().events).toHaveLength(0);
    expect(warn).not.toHaveBeenCalled();
  });

  it("does not move the clock after a seek made during the gap", () => {
    store().seek(lastTransfer.timestamp);
    play(lastSnapshot.as_of);
    vi.advanceTimersByTime(100); // the gap is 300 ms at 1x
    store().seek(at("10:15"));
    vi.advanceTimersByTime(60_000);
    expect(store()).toMatchObject({ asOf: at("10:15"), status: "paused" });
  });
});
